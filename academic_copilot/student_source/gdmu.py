"""GDMUStudentDataSource — GDMU/EAMS 离线数据源（Commit 34）。

第三个具体 StudentDataSource adapter，证明 Commit 31 的 Source 抽象对
**真实教务系统（GDMU/EAMS）形状**的数据同样 source-agnostic：

    Fixture / Imported / GDMU（离线 raw）
        │
        ▼
    StudentDataSnapshot
        │
        ▼
    Profile / Context / Planning / Explanation / Dashboard / WebUI

布局：gdmu_root/<student_hash>.json（默认 academic_copilot/data/gdmu/students）。

本 Commit 是 **OFFLINE / READ-ONLY / FIXTURE-BASED**，不是 LIVE EAMS 连接器：
- 零网络、零 CAS、零 Cookie、零登录、零教务写操作、零实时抓取；
- 只做「读取 + 严格校验 + 确定性归一化 → StudentDataSnapshot」；
- 不 import ADE / student_profile / kernel / MCP / web 框架 /
  requests / urllib / socket / sqlite；零写入、零网络；
- 不计算 GPA / 风险 / 毕业判定 / 规划 / 推荐（业务语义仍在
  ProfileBuilder / Intelligence 层）。

数据契约（docs/GDMU_STUDENT_DATA_SOURCE.md）：
- raw fixture 使用**真实 EAMS 原始字段词汇**（kcmc/kcdm/xf/cj/xq/kcxzmc/
  ksxz/sfzx、zymc/zydm/nj/xszt），**不提前转成 snapshot 口径**；
- 未来真实接入时，Live GDMU Acquisition 层负责抓取 + 脱敏 + 哈希，
  再把 raw 数据交给本 adapter——网络/CAS 逻辑绝不放进来。

安全：未知字段（含 PII / 凭据 / 拼写错误）默认拒绝；student_hash 必须
为确定性 hex 且与文件名一致（防 A 文件伪装 B 学生）。
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from academic_copilot.student_source.errors import (
    InvalidStudentHashError,
    SourceUnavailableError,
    StudentNotFoundError,
)
from academic_copilot.student_source.model import StudentDataSnapshot
from academic_copilot.student_source.source import validate_student_hash

__all__ = ["DEFAULT_GDMU_ROOT", "GDMUStudentDataSource"]

# 默认 GDMU raw 根：academic_copilot/data/gdmu/students
DEFAULT_GDMU_ROOT = (
    Path(__file__).resolve().parents[1] / "data" / "gdmu" / "students"
)

# 当前支持的 GDMU raw schema 版本（docs/GDMU_STUDENT_DATA_SOURCE.md）
SCHEMA_VERSION = 1

# student_hash 形态：确定性 hex（16 位 fixture 哈希或 64 位 SHA-256）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")

# ── 字段白名单（未知字段 = PII/凭据/拼写错误 → 拒绝）──────────
# 顶层：schema_version / student_hash / academic_year / profile / transcript
_ALLOWED_TOP_KEYS = frozenset(
    {"schema_version", "student_hash", "academic_year", "profile", "transcript"}
)
# profile（学籍）：zymc 专业名 / zydm 专业代码 / nj 年级 / xszt 学籍状态
_ALLOWED_PROFILE_KEYS = frozenset({"zymc", "zydm", "nj", "xszt"})
# transcript（成绩）：items 数组（镜像真实 EAMS CJ 响应 envelope）
_ALLOWED_TRANSCRIPT_KEYS = frozenset({"items"})
# 课程 item：映射字段（kcmc/kcdm/kch/xf/cj/xq）+
# 校验后确定性丢弃的元数据（kcxzmc/ksxz/sfzx——快照无对应语义字段）
_ALLOWED_ITEM_KEYS = frozenset(
    {"kcmc", "kcdm", "kch", "xf", "cj", "xq", "kcxzmc", "ksxz", "sfzx"}
)

# 必填字段（顶层）
_REQUIRED_TOP_KEYS = ("student_hash", "profile", "transcript")

# ── 集中式字段映射（避免 mapping 散落 if/else）────────────────
# GDMU 学籍状态 → StudentDataSnapshot.current_status
# （仅确定性 source-level normalization；无对应语义的值 → 拒绝，不发明）
_XSZT_TO_STATUS: dict[str, str] = {
    "在读": "ACTIVE",
    "在校": "ACTIVE",
    "在籍": "ACTIVE",
    "毕业": "GRADUATED",
    "已毕业": "GRADUATED",
    "退学": "BLOCKED",
    "开除学籍": "BLOCKED",
}

# 非数字成绩的通过等级（与 bridge._PASSING_LEVELS 同口径）
_PASSING_LEVELS = frozenset({"优秀", "良好", "中等", "及格", "合格"})
# 非数字成绩的非通过等级
_FAILING_LEVELS = frozenset({"不及格"})
# 缺考 / 未录入占位符（不产生 grade，映射未通过——成绩单口径只有通过与未通过）
_SCORE_PLACEHOLDERS = frozenset({"--", "—", "缺考", "/"})


def _is_finite_number(value: Any) -> bool:
    """真数字（int/float，非 bool，有限）。"""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _parse_grade(value: Any) -> tuple[float | None, str]:
    """成绩 → (grade_float|None, status)；非法 → ValueError（上层转 SOURCE_UNAVAILABLE）。

    数字（int/float/数字字符串，0-100）→ (float, PASSED if >=60 else FAILED)
    通过等级（优秀/良好/中等/及格/合格）→ (None, PASSED)
    非通过等级（不及格）→ (None, FAILED)
    占位符（-- / — / 缺考 / /）/ None / 空 → (None, FAILED)  ← 成绩单口径
    其他（bool / NaN / 越界 / 未知文本）→ ValueError（fail-fast，不臆造）
    """
    if value is None:
        return None, "FAILED"
    if isinstance(value, bool):
        raise ValueError(f"成绩不能为布尔: {value!r}")  # noqa: TRY004
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise ValueError(f"成绩非有限数: {value!r}")
        grade = float(value)
        if not 0.0 <= grade <= 100.0:
            raise ValueError(f"成绩越界（0-100）: {value!r}")
        return grade, "PASSED" if grade >= 60 else "FAILED"
    text = str(value).strip()
    if not text or text in _SCORE_PLACEHOLDERS:
        return None, "FAILED"
    try:
        grade = float(text)
    except ValueError:
        grade = None
    else:
        if not math.isfinite(grade) or not 0.0 <= grade <= 100.0:
            raise ValueError(f"成绩越界（0-100）: {value!r}")
        return grade, "PASSED" if grade >= 60 else "FAILED"
    if text in _PASSING_LEVELS:
        return None, "PASSED"
    if text in _FAILING_LEVELS:
        return None, "FAILED"
    raise ValueError(f"无法识别的成绩: {value!r}")


def _parse_credit(value: Any) -> float:
    """学分 → float；非法（非数字/负/NaN/Infinity/bool）→ ValueError。"""
    if isinstance(value, bool):
        raise ValueError(f"学分不能为布尔: {value!r}")  # noqa: TRY004
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)) or float(value) < 0.0:
            raise ValueError(f"学分非法: {value!r}")
        return float(value)
    text = str(value).strip()
    try:
        credit = float(text)
    except ValueError as e:
        raise ValueError(f"学分非法: {value!r}") from e
    if not math.isfinite(credit) or credit < 0.0:
        raise ValueError(f"学分非法: {value!r}")
    return credit


def _parse_semester(value: Any) -> Any:
    """学期原样透传（str/int/float）；None/空串 → None；其他 → ValueError。

    快照 semester 为 Any，本 adapter 不做格式归一化（学期归一化属于
    既有 bridge / 未来 Acquisition 层职责，避免引入额外破坏点）。
    """
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"学期不能为布尔: {value!r}")  # noqa: TRY004
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"学期非法: {value!r}")
        return value
    if isinstance(value, str):
        text = value.strip()
        return text or None
    raise ValueError(f"学期非法: {value!r}")


class GDMUStudentDataSource:
    """GDMU/EAMS 离线数据源（本地 raw JSON → StudentDataSnapshot，只读确定性）。"""

    def __init__(self, gdmu_root: str | Path | None = None):
        self._root = (
            Path(gdmu_root) if gdmu_root is not None else DEFAULT_GDMU_ROOT
        )

    @property
    def gdmu_root(self) -> Path:
        return self._root

    # ── 单学生查找 ───────────────────────────────────────

    def get_snapshot(self, student_hash: str) -> StudentDataSnapshot:
        """student_hash → StudentDataSnapshot（<hash>.json，只读）。

        - 标识空白 / 非 16-64 hex → InvalidStudentHashError
          （hex 形态天然拒绝路径穿越输入）；
        - 文件不存在 → StudentNotFoundError；
        - 内容非法（含文件名/内容哈希不一致）→ SourceUnavailableError。
        """
        key = self._normalize_key(student_hash)
        path = self._root / f"{key}.json"
        if not path.exists():
            raise StudentNotFoundError(f"学生档案不存在: {key}")
        data = self._read_file(path)
        return self._snapshot_from_gdmu(data, expected_hash=key, path=path)

    # ── 从 acquisition payload 构造（单向依赖：只依赖 dict）──

    @classmethod
    def from_payload(
        cls, payload: dict, student_hash: str
    ) -> StudentDataSnapshot:
        """sanitized raw payload dict → StudentDataSnapshot（source normalization）。

        消费 acquisition 层产出的 sanitized payload（含 schema_version /
        student_hash / profile / transcript），做 source-level 归一化
        （EAMS 词汇 → 快照字段）。

        只依赖普通 dict（**不 import acquisition**，保持单向依赖）；
        白名单校验作为纵深防御的第二道防线（即使 acquisition 漏了
        敏感字段，本层 schema 白名单也会拒绝）。
        """
        key = cls._normalize_key(student_hash)
        return cls._snapshot_from_gdmu(
            payload, expected_hash=key, path=Path("payload")
        )

    # ── 学生清单（只读元数据）────────────────────────────

    def list_students(self) -> list[dict]:
        """GDMU 学生清单（确定性排序；损坏/不一致文件跳过）。

        每行 {student_hash, major, major_code, name}——name 恒为空串
        （raw 格式无姓名；真实 adapter 禁止携带 PII）；不含文件路径。
        """
        rows: list[dict] = []
        if not self._root.exists():
            return rows
        for path in sorted(self._root.glob("*.json")):
            try:
                data = self._read_file(path)
                snapshot = self._snapshot_from_gdmu(
                    data, expected_hash=path.stem.lower(), path=path
                )
            except SourceUnavailableError:
                continue
            rows.append(
                {
                    "student_hash": snapshot.student_hash,
                    "major": snapshot.major,
                    "major_code": snapshot.major_code,
                    "name": "",
                }
            )
        return rows

    # ── 校验 / 归一化 ────────────────────────────────────

    @staticmethod
    def _normalize_key(student_hash: str) -> str:
        """标识校验 + 归一化：空白/非 hex → INVALID_STUDENT_HASH。

        仅接受确定性脱敏哈希（hex）；hex 大小写归一化为小写，保证
        跨平台（大小写敏感文件系统）查找与内容比对确定性一致。
        """
        key = validate_student_hash(student_hash)
        if not _HEX_HASH.match(key):
            raise InvalidStudentHashError(
                "student_hash must be a deterministic hex hash "
                f"(16-64 hex), got: {key!r}"
            )
        return key.lower()

    @staticmethod
    def _read_file(path: Path) -> dict:
        """读取并校验 JSON 结构；坏数据 → SOURCE_UNAVAILABLE。"""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise SourceUnavailableError(
                f"GDMU 文件读取失败: {path.name}: {e}"
            ) from e
        if not isinstance(data, dict):
            raise SourceUnavailableError(
                f"GDMU 文件结构异常（非对象）: {path.name}"
            )
        return data

    @classmethod
    def _snapshot_from_gdmu(
        cls, data: dict, *, expected_hash: str, path: Path
    ) -> StudentDataSnapshot:
        """schema v1 严格校验 → StudentDataSnapshot（任何不合法 → SOURCE_UNAVAILABLE）。

        校验顺序（fail-fast）：
        1) schema_version 必须为 SCHEMA_VERSION；
        2) 顶层键白名单（未知键 = PII/凭据/拼写错误，拒绝）；
        3) 必填字段（student_hash / profile / transcript）；
        4) student_hash 必须为 hex 且与 expected_hash（文件名）一致；
        5) academic_year 类型；profile 结构（含 xszt 映射）；transcript items；
        6) 课程逐个校验（学分 / 成绩 / 状态 / 重复 ID / 未知字段 / 元数据）；
        7) StudentDataSnapshot 模型再校验（兜底，ValueError → SOURCE_UNAVAILABLE）。
        """
        if not (
            isinstance(data.get("schema_version"), int)
            and not isinstance(data.get("schema_version"), bool)
            and data.get("schema_version") == SCHEMA_VERSION
        ):
            raise SourceUnavailableError(
                f"不支持的 schema_version: {data.get('schema_version')!r}"
                f"（仅支持 {SCHEMA_VERSION}）: {path.name}"
            )
        unknown = set(data) - _ALLOWED_TOP_KEYS
        if unknown:
            raise SourceUnavailableError(
                f"未知顶层字段（可能含 PII/凭据）: {sorted(unknown)}: {path.name}"
            )
        for field in _REQUIRED_TOP_KEYS:
            if field not in data:
                raise SourceUnavailableError(
                    f"缺少必填字段: {field}: {path.name}"
                )
        raw_hash = str(data["student_hash"] or "")
        if not _HEX_HASH.match(raw_hash):
            raise SourceUnavailableError(
                f"student_hash 非法（非 hex 哈希）: {raw_hash!r}: {path.name}"
            )
        content_hash = raw_hash.lower()
        if content_hash != expected_hash:
            raise SourceUnavailableError(
                f"student_hash 与文件标识不一致: {content_hash} != {expected_hash}: "
                f"{path.name}"
            )
        if "academic_year" in data and not isinstance(
            data["academic_year"], str
        ):
            raise SourceUnavailableError(
                f"academic_year 必须为字符串: {path.name}"
            )
        profile = cls._validate_profile(data["profile"], path)
        items = cls._validate_items(data["transcript"], path)
        try:
            return StudentDataSnapshot.from_dict(
                {
                    "student_hash": content_hash,
                    "major": profile["major"],
                    "major_code": profile["major_code"],
                    "grade": profile["grade"],
                    "academic_year": str(data.get("academic_year") or ""),
                    "completed_courses": items,
                    "credits_earned": 0.0,  # 缺省由 PASSED 学分推导（模型同口径）
                    "current_status": profile["status"],
                }
            )
        except (TypeError, ValueError) as e:
            raise SourceUnavailableError(
                f"GDMU 数据不合法: {e}: {path.name}"
            ) from e

    @classmethod
    def _validate_profile(cls, raw: Any, path: Path) -> dict:
        """学籍 profile 严格校验 → {major, major_code, grade, status}。"""
        if not isinstance(raw, dict):
            raise SourceUnavailableError(
                f"profile 必须为对象: {path.name}"
            )
        unknown = set(raw) - _ALLOWED_PROFILE_KEYS
        if unknown:
            raise SourceUnavailableError(
                f"profile 未知字段（可能含 PII/凭据）: {sorted(unknown)}: {path.name}"
            )
        zymc = str(raw.get("zymc") or "").strip()
        if not zymc:
            raise SourceUnavailableError(f"profile 缺少 zymc: {path.name}")
        for field in ("zydm", "nj", "xszt"):
            if field in raw and not isinstance(raw[field], str):
                raise SourceUnavailableError(
                    f"profile.{field} 必须为字符串: {path.name}"
                )
        xszt = str(raw.get("xszt") or "").strip()
        status = _XSZT_TO_STATUS.get(xszt, "ACTIVE") if not xszt else (
            _XSZT_TO_STATUS.get(xszt)
        )
        if status is None:
            raise SourceUnavailableError(
                f"profile.xszt 无对应语义（拒绝臆造）: {xszt!r}: {path.name}"
            )
        return {
            "major": zymc,
            "major_code": str(raw.get("zydm") or "").strip(),
            "grade": str(raw.get("nj") or "").strip(),
            "status": status,
        }

    @classmethod
    def _validate_items(cls, raw: Any, path: Path) -> list[dict]:
        """transcript.items 严格校验 → 归一化课程 dict 列表（保持文件顺序）。"""
        if not isinstance(raw, dict):
            raise SourceUnavailableError(
                f"transcript 必须为对象: {path.name}"
            )
        unknown = set(raw) - _ALLOWED_TRANSCRIPT_KEYS
        if unknown:
            raise SourceUnavailableError(
                f"transcript 未知字段: {sorted(unknown)}: {path.name}"
            )
        if "items" not in raw:
            raise SourceUnavailableError(f"transcript 缺少 items: {path.name}")
        items = raw["items"]
        if not isinstance(items, list):
            raise SourceUnavailableError(
                f"transcript.items 必须为数组: {path.name}"
            )
        seen_ids: set[str] = set()
        normalized: list[dict] = []
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                raise SourceUnavailableError(
                    f"课程 #{idx} 必须为对象: {path.name}"
                )
            unknown = set(item) - _ALLOWED_ITEM_KEYS
            if unknown:
                raise SourceUnavailableError(
                    f"课程 #{idx} 未知字段（可能含 PII/凭据）: "
                    f"{sorted(unknown)}: {path.name}"
                )
            name = str(item.get("kcmc") or "").strip()
            if not name:
                raise SourceUnavailableError(
                    f"课程 #{idx} 缺少 kcmc: {path.name}"
                )
            kcdm = str(item.get("kcdm") or "").strip()
            kch = str(item.get("kch") or "").strip()
            course_id = kcdm or kch
            if not course_id:
                raise SourceUnavailableError(
                    f"课程 #{idx} 缺少 kcdm/kch: {path.name}"
                )
            if course_id in seen_ids:
                raise SourceUnavailableError(
                    f"课程 #{idx} 课程代码重复: {course_id}: {path.name}"
                )
            seen_ids.add(course_id)
            if "xf" not in item:
                raise SourceUnavailableError(
                    f"课程 #{idx} 缺少 xf: {path.name}"
                )
            try:
                credits = _parse_credit(item["xf"])
                grade, status = _parse_grade(item.get("cj"))
                semester = _parse_semester(item.get("xq"))
            except ValueError as e:
                raise SourceUnavailableError(
                    f"课程 #{idx} {e}: {path.name}"
                ) from e
            cls._validate_metadata(item, idx, path)
            normalized.append(
                {
                    "course_id": course_id,
                    "course_name": name,
                    "credits": credits,
                    "grade": grade,
                    "semester": semester,
                    "status": status,
                }
            )
        return normalized

    @staticmethod
    def _validate_metadata(item: dict, idx: int, path: Path) -> None:
        """校验后确定性丢弃的元数据字段（kcxzmc/ksxz/sfzx）。

        快照 SourceCourseRecord 无 course_type / 补考 / 重修字段——
        这些字段类型校验通过后丢弃（不发明快照语义）；类型非法 → 拒绝。
        """
        for field in ("kcxzmc", "ksxz", "sfzx"):
            if field not in item:
                continue
            value = item[field]
            if isinstance(value, bool) or not isinstance(
                value, (str, int, float)
            ):
                raise SourceUnavailableError(
                    f"课程 #{idx} {field} 非法: {value!r}: {path.name}"
                )
            if isinstance(value, str) and not value.strip():
                raise SourceUnavailableError(
                    f"课程 #{idx} {field} 为空: {path.name}"
                )
