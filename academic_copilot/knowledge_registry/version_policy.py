"""KnowledgeRelease Version Policy（Commit 15 Step 2）。

版本互斥策略：**同 major 同一时刻至多一个生效发布（RELEASED）**，
新版本发布自动替代旧版本（旧 RELEASED → SUPERSEDED），历史记录保留。

- check(major)：检测同 major 的生效发布——正常 0/1 条；>1 条（Commit 14
  遗留数据或并发发布）为异常态，暴露给审计/调用方；
- supersede_old(major)：发布新版本时，自动把同 major 当前 RELEASED 的旧发布
  全部标记 SUPERSEDED（自动收敛：即使异常态存在多条 RELEASED 也全部替代，
  保证「单一生效版本」不变量）；
- **rollback 不触发 supersede**：回滚只是把一条 RELEASED 标记 ROLLED_BACK，
  不会去替代其他发布（回滚后该 major 可能 0 个生效，需人工重新发布）。

只做状态流转与检测；不修改任何产物内容、不自动发布、不参与任何毕业判定。
"""

from __future__ import annotations

from academic_copilot.knowledge_registry.release import ReleaseStatus
from academic_copilot.knowledge_registry.release_repository import (
    KnowledgeReleaseRepository,
)


class VersionPolicy:
    """同 major 版本互斥策略（生效发布唯一性）。"""

    def __init__(self, release_repository: KnowledgeReleaseRepository | None = None):
        self._releases = release_repository or KnowledgeReleaseRepository()

    def check(self, major: str) -> dict:
        """检测同 major 的生效发布（RELEASED）。

        返回：
        {
          major,
          released_count: 生效发布数量（正常 0/1；>1 为异常态），
          multiple: released_count > 1，
          released_releases: 生效发布列表（{release_id, version, released_at}），
        }
        """
        released = [
            r
            for r in self._releases.list_by_major(major)
            if r.status == ReleaseStatus.RELEASED
        ]
        return {
            "major": major,
            "released_count": len(released),
            "multiple": len(released) > 1,
            "released_releases": [
                {
                    "release_id": r.release_id,
                    "version": r.version,
                    "released_at": r.released_at,
                }
                for r in released
            ],
        }

    def supersede_old(self, major: str) -> list[str]:
        """发布新版本时自动替代旧版本：同 major 所有 RELEASED → SUPERSEDED。

        先 check（审计当前生效态，含异常态检测），再逐条替代；
        返回被替代的 release_id 列表（无生效发布 → 空列表）。
        """
        status = self.check(major)
        superseded: list[str] = []
        for release in status["released_releases"]:
            self._releases.supersede(release["release_id"])
            superseded.append(release["release_id"])
        return superseded
