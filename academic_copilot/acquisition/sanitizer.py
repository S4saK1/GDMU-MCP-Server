"""确定性脱敏层（Commit 35 重点）。

sanitize_gdmu_payload() —— External Raw Data → Safe Raw Data 的
**拒绝型** sanitizer：

    Raw External Data
        ↓ Sanitizer（credential / PII 默认 REJECT，不静默删除）
    Safe Raw Data
        ↓ GDMUStudentDataSource（source 白名单纵深防御）
    StudentDataSnapshot

设计原则：
- **credential / PII 默认 REJECT**（不静默删除后继续——静默删除会掩盖
  数据泄漏，fail-fast 才能暴露问题）；
- **明确允许的展示字段**由 source 层白名单（gdmu.py `_ALLOWED_*_KEYS`）
  再校验——sanitizer（黑名单按语义）+ source（白名单按 schema）两层互补，
  纵深防御；
- 本 sanitizer 是「最后一道防线」：未来 Live Acquisition 在抓取后负责
  剥离 PII（学号→哈希、姓名/证件/手机删除）；若剥离后仍残留敏感字段，
  本 sanitizer 拒绝（fail-fast），绝不静默放行；
- 不 import ADE / student_profile / kernel / mcp / webui / 网络库。

注意：本 sanitizer 只做**拒绝**，不做**转换**（学号哈希、姓名删除是
Live Acquisition 的职责，不属于 sanitizer 的拒绝语义）。
"""

from __future__ import annotations

from typing import Any

from academic_copilot.acquisition.errors import SanitizationError

__all__ = ["sanitize_gdmu_payload"]

# credential 字段（REJECT）——认证 / 会话 / 密钥
_CREDENTIAL_KEYS = frozenset(
    {
        "password",
        "passwd",
        "pwd",
        "cookie",
        "token",
        "session",
        "auth",
        "authorization",
        "cas_ticket",
        "ticket",
        "jw_session",
        "secret",
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
    }
)

# PII 字段（REJECT）——身份 / 证件 / 联系 / 出生 / 考生信息
_PII_KEYS = frozenset(
    {
        "xh",  # 学号
        "xm",  # 姓名
        "sfzhm",  # 身份证号
        "zjhm",  # 证件号码
        "sjh",  # 手机号
        "phone",
        "mobile",
        "id_card",
        "idcard",
        "csrq",  # 出生日期
        "birth",
        "birthday",
        "student_id",  # 明文学号（区别于 student_hash）
        "name",  # 姓名
        "ksh",  # 考生号
        "zkzh",  # 准考证号
        "email",
        "address",
        "hkszd",  # 户口所在地
        "syd",  # 生源地
    }
)


def sanitize_gdmu_payload(payload: Any) -> dict:
    """校验 payload 不含 credential/PII 字段；含 → SanitizationError（REJECT）。

    - payload 必须为 dict；
    - 递归扫描所有嵌套键（dict 键，含 list 内元素），命中
      credential / PII 黑名单 → REJECT；
    - 通过 → 原样返回（不静默删除、不转换）。
    """
    if not isinstance(payload, dict):
        raise SanitizationError(
            f"payload 必须为对象，got: {type(payload).__name__}"
        )
    _scan_keys(payload)
    return payload


def _scan_keys(node: Any) -> None:
    """递归扫描所有 dict 键，命中敏感字段 → SanitizationError。"""
    if isinstance(node, dict):
        for key in node:
            if key in _CREDENTIAL_KEYS or key in _PII_KEYS:
                raise SanitizationError(
                    f"拒绝敏感字段（credential/PII）: {key!r}"
                )
            _scan_keys(node[key])
    elif isinstance(node, list):
        for item in node:
            _scan_keys(item)
