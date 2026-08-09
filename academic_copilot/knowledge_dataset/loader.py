"""DatasetLoader — Academic Knowledge Dataset 加载器（Commit 23 修正）。

从 academic_copilot/data/knowledge/<major_code>_<name>/<version>/ 读取
major.json / courses.json / graduation.json → MajorKnowledgePackage。

- load_major(major_code, version)：按专业代码 + 版本加载（目录按 <code>_<name> 匹配）；
- load_major_by_name(name, version)：按专业名加载（MCP 查询入口，如 医学影像技术）；
- list_majors()：扫描数据集根目录（只读元数据，不加载课程）；
- 只做文件读取与结构解析；语义校验（学分一致性 / 引用有效性 / 版本一致性）
  全部交给 validator（validator 只校验，不加载文件）。

缺失文件 / JSON 解析失败 → DatasetLoadError（fail-fast，不静默补全）。
"""

from __future__ import annotations

import json
from pathlib import Path

from academic_copilot.knowledge_dataset.model import (
    Course,
    GraduationModule,
    MajorKnowledgePackage,
)

# 数据集根目录（<repo>/academic_copilot/data/knowledge）
_DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "data" / "knowledge"

_FILES = ("major.json", "courses.json", "graduation.json")

__all__ = ["DatasetLoadError", "DatasetLoader"]


class DatasetLoadError(ValueError):
    """数据集加载失败（目录缺失 / 文件缺失 / JSON 解析失败 / 版本不匹配）。"""


class DatasetLoader:
    """Academic Knowledge Dataset 加载器。"""

    def __init__(self, root: str | Path | None = None):
        self._root = Path(root) if root is not None else _DEFAULT_ROOT

    @property
    def root(self) -> Path:
        return self._root

    # ── 扫描 ──────────────────────────────────────────────

    def list_majors(self) -> list[dict]:
        """数据集根目录下全部专业版本（确定性排序）。

        每条：{major_code, major_name, version, directory}。
        目录名形如 <major_code>_<major_name>（major_code 为 6 位代码，匹配失败跳过）。
        """
        majors: list[dict] = []
        if not self._root.exists():
            return majors
        for directory in sorted(p for p in self._root.iterdir() if p.is_dir()):
            parts = directory.name.split("_", 1)
            # 专业代码：6 位数字（如 050201）或 6 位数字 + T（如 080910T）
            code = parts[0] if len(parts) == 2 else ""
            if not (code.isdigit() or (code.endswith("T") and code[:-1].isdigit())):
                continue
            major_code, major_name = code, parts[1]
            for version_dir in sorted(p for p in directory.iterdir() if p.is_dir()):
                majors.append(
                    {
                        "major_code": major_code,
                        "major_name": major_name,
                        "version": version_dir.name,
                        "directory": str(version_dir),
                    }
                )
        return majors

    # ── 目录解析 ──────────────────────────────────────────

    def find_dir(self, major_code: str, version: str) -> Path:
        """按 major_code + version 定位数据集目录；找不到抛 DatasetLoadError。"""
        if not self._root.exists():
            raise DatasetLoadError(f"数据集根目录不存在: {self._root}")
        candidates = [
            d
            for d in self._root.iterdir()
            if d.is_dir() and d.name.startswith(f"{major_code}_")
        ]
        if not candidates:
            raise DatasetLoadError(
                f"专业不存在: {major_code}（数据集根目录 {self._root}）"
            )
        for directory in sorted(candidates):
            version_dir = directory / version
            if version_dir.is_dir() and all(
                (version_dir / f).is_file() for f in _FILES
            ):
                return version_dir
        raise DatasetLoadError(
            f"版本不存在或不完整: {major_code}@{version}"
            f"（需要 {', '.join(_FILES)}，目录 {self._root}）"
        )

    def find_dir_by_name(self, name: str, version: str) -> Path:
        """按专业名 + version 定位目录；找不到抛 DatasetLoadError。"""
        if not self._root.exists():
            raise DatasetLoadError(f"数据集根目录不存在: {self._root}")
        for directory in sorted(p for p in self._root.iterdir() if p.is_dir()):
            parts = directory.name.split("_", 1)
            if len(parts) != 2 or parts[1] != name:
                continue
            version_dir = directory / version
            if version_dir.is_dir() and all(
                (version_dir / f).is_file() for f in _FILES
            ):
                return version_dir
        raise DatasetLoadError(
            f"专业不存在: {name}@{version}（数据集根目录 {self._root}）"
        )

    # ── 加载 ──────────────────────────────────────────────

    def load_major(self, major_code: str, version: str) -> MajorKnowledgePackage:
        """按专业代码加载一个版本 → MajorKnowledgePackage。"""
        return self.load_package_dir(self.find_dir(major_code, version))

    def load_major_by_name(
        self, name: str, version: str
    ) -> MajorKnowledgePackage:
        """按专业名加载一个版本 → MajorKnowledgePackage（MCP 查询入口）。"""
        return self.load_package_dir(self.find_dir_by_name(name, version))

    def load_major_any(self, major: str, version: str) -> MajorKnowledgePackage:
        """按任意形态加载（Commit 24）：专业名 / 专业代码 / 名称(代码) 三种形态。

        - "医学影像技术"（专业名）→ load_major_by_name
        - "101003" / "080910T"（代码）→ load_major
        - "医学影像技术(101003)"（registry 字符串）→ 解析代码后 load_major
        """
        raw = str(major).strip()
        code = raw[raw.find("(") + 1:-1] if "(" in raw and raw.endswith(")") else raw
        if code.isdigit() or code.endswith("T"):
            return self.load_major(code, version)
        return self.load_major_by_name(raw, version)

    def load_package_dir(self, directory: str | Path) -> MajorKnowledgePackage:
        """从数据集目录加载知识包（目录含 major.json/courses.json/graduation.json）。"""
        directory = Path(directory)
        major = self._read_json(directory / "major.json", "major.json")
        courses = self._read_json(directory / "courses.json", "courses.json")
        graduation = self._read_json(
            directory / "graduation.json", "graduation.json"
        )
        package = MajorKnowledgePackage(
            name=str(major.get("name") or ""),
            major_code=str(major.get("major_code") or ""),
            college=str(major.get("college") or ""),
            degree=str(major.get("degree") or ""),
            duration=int(major.get("duration") or 4),
            version=str(major.get("version") or ""),
            academic_year=str(major.get("academic_year") or ""),
            total_credits=float(major.get("total_credits") or 0.0),
            source_type=str(major.get("source_type") or "imported"),
            source_note=str(major.get("source_note") or ""),
            provenance=dict(major.get("provenance") or {}),
            courses=tuple(
                Course.from_dict(c)
                for c in courses.get("courses", ())
                if isinstance(c, dict)
            ),
            modules=tuple(
                GraduationModule.from_dict(m)
                for m in graduation.get("modules", ())
                if isinstance(m, dict)
            ),
            requirements=dict(graduation.get("requirements") or {}),
            root=str(directory),
            file_meta={
                "courses": {
                    "schema_version": courses.get("schema_version"),
                    "major_code": courses.get("major_code"),
                    "major_name": courses.get("major_name"),
                    "version": courses.get("version"),
                    "source_type": courses.get("source_type"),
                },
                "graduation": {
                    "schema_version": graduation.get("schema_version"),
                    "major_code": graduation.get("major_code"),
                    "major_name": graduation.get("major_name"),
                    "version": graduation.get("version"),
                    "total_credits": graduation.get("total_credits"),
                },
            },
        )
        return package

    @staticmethod
    def _read_json(path: Path, label: str) -> dict:
        """读 JSON；文件缺失 / 解析失败 / 非对象 → DatasetLoadError。"""
        if not path.exists():
            raise DatasetLoadError(f"数据集文件缺失: {label}（{path}）")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise DatasetLoadError(f"数据集 JSON 解析失败: {label}（{path}）: {exc}") from exc
        if not isinstance(data, dict):
            raise DatasetLoadError(f"数据集文件必须是 JSON 对象: {label}（{path}）")
        return data
