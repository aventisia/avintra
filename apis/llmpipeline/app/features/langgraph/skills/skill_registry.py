from collections import OrderedDict

from app.core.env_utils import normalize_env_type
from app.core.logger import logger
from app.core.space_utils import normalize_space_id
from app.features.langgraph.schemas.skill_schema import SkillConfig

MAX_VISIBLE_SKILL_KEYS = 4096


class SkillRegistry:
    """
    Stores and manages platform skills discovered from ``SKILL.md`` files.

    A skill is currently a lightweight name/description item that the
    planner uses to decide whether it is relevant for a user request.

    Custom skills loaded from the database are kept in a separate
    tenant-scoped namespace so that they can be refreshed per request and
    do not collide with platform filesystem skills.
    """

    def __init__(self):
        self._skills: dict[str, SkillConfig] = {}
        self._custom_skills: dict[str, dict[str, SkillConfig]] = {}
        self._visible_skill_names: OrderedDict[
            tuple[str, str, str, str], frozenset[str]
        ] = OrderedDict()

    def register(
        self,
        skill: SkillConfig,
    ) -> None:
        """
        Register a single skill configuration.
        """

        if skill.name in self._skills:
            logger.warning(
                "Replacing existing skill: %s",
                skill.name,
            )

        self._skills[skill.name] = skill

        logger.debug(
            "Registered skill: %s",
            skill.name,
        )

    def register_many(
        self,
        skills: list[SkillConfig],
    ) -> None:
        """
        Register multiple skills at once.
        """

        for skill in skills:
            self.register(skill)

    def get(
        self,
        name: str,
    ) -> SkillConfig | None:
        """
        Get a skill configuration by name (case-insensitive fallback).
        """

        skill = self._skills.get(name)
        if skill is not None:
            return skill
        lowered = name.casefold()
        for key, candidate in self._skills.items():
            if key.casefold() == lowered:
                return candidate
        return None

    def get_tenant_skill(
        self,
        name: str,
        tenant_id: str | None,
    ) -> SkillConfig | None:
        """Resolve a skill by name against the tenant namespace only.

        Unlike ``get_for_tenant``, this never falls back to the platform
        filesystem registry, so stale codebase skills cannot reach the prompt
        once the database seed is stopped. Lookup is case-insensitive
        (exact match first, then ``casefold`` scan) so ``/Skill`` typed by a
        user still resolves to the configured ``skill`` casing.
        """

        if not tenant_id:
            return None
        bucket = self._custom_skills.get(tenant_id, {})
        skill = bucket.get(name)
        if skill is not None:
            return skill
        lowered = name.casefold()
        for key, candidate in bucket.items():
            if key.casefold() == lowered:
                return candidate
        return None

    def get_active_tenant_skills(
        self,
        tenant_id: str | None,
    ) -> list[SkillConfig]:
        """Return active skills from the tenant namespace only."""

        if not tenant_id:
            return []
        return [
            skill
            for skill in self._custom_skills.get(tenant_id, {}).values()
            if skill.is_active
        ]

    def get_all(
        self,
    ) -> list[SkillConfig]:
        """
        Get all registered skill configurations.
        """

        return list(self._skills.values())

    def get_active(
        self,
    ) -> list[SkillConfig]:
        """
        Get skills that are available for routing.
        """

        return [
            skill
            for skill in self._skills.values()
            if skill.is_active
        ]

    def exists(
        self,
        name: str,
    ) -> bool:
        """
        Check whether a skill is registered.
        """

        return name in self._skills

    def names(
        self,
    ) -> list[str]:
        """
        Return all registered skill names.
        """

        return list(self._skills.keys())

    def names_for_tenant(
        self,
        tenant_id: str,
    ) -> list[str]:
        """
        Return skill names registered for a specific tenant.
        """

        return list(self._custom_skills.get(tenant_id, {}).keys())

    def remove(
        self,
        name: str,
    ) -> bool:
        """
        Remove a registered skill.
        """

        if name not in self._skills:
            logger.warning(
                "Skill not found for removal: %s",
                name,
            )
            return False

        del self._skills[name]

        logger.debug(
            "Removed skill: %s",
            name,
        )

        return True

    def register_for_tenant(
        self,
        tenant_id: str,
        skill: SkillConfig,
    ) -> None:
        """
        Register a custom skill under a tenant namespace.

        Tenant-scoped skills are layered on top of platform skills during
        runtime so each tenant only sees their own custom skills plus the
        platform defaults.
        """

        if tenant_id not in self._custom_skills:
            self._custom_skills[tenant_id] = {}

        self._custom_skills[tenant_id][skill.name] = skill

        logger.debug(
            "Registered tenant skill: %s for tenant %s",
            skill.name,
            tenant_id,
        )

    def replace_tenant_skills(
        self,
        tenant_id: str,
        skills: list[SkillConfig],
    ) -> None:
        """
        Replace a tenant's custom skills in one assignment so concurrent
        readers never see a partially loaded namespace.
        """

        self._custom_skills[tenant_id] = {skill.name: skill for skill in skills}

    @staticmethod
    def _visible_skill_key(
        tenant_id: str,
        user_id: str,
        space_id: str,
        env_type: str,
    ) -> tuple[str, str, str, str]:
        return (
            tenant_id,
            user_id,
            str(normalize_space_id(space_id) or ""),
            normalize_env_type(env_type),
        )

    def set_visible_skill_names(
        self,
        tenant_id: str,
        user_id: str,
        space_id: str,
        names: set[str],
        env_type: str = "",
    ) -> None:
        """Record the tenant skills this person may see here.

        The same allowlist gates skill scripts and landing-chat skills. The
        space and environment join the key because the registry is process-wide
        and turns of the same person in different spaces or environments run
        concurrently. Names are casefolded so lookup does not depend on the
        casing a model or a skill's front matter uses.
        """

        key = self._visible_skill_key(tenant_id, user_id, space_id, env_type)
        self._visible_skill_names[key] = frozenset(name.casefold() for name in names)
        self._visible_skill_names.move_to_end(key)
        while len(self._visible_skill_names) > MAX_VISIBLE_SKILL_KEYS:
            self._visible_skill_names.popitem(last=False)

    def clear_visible_skill_names(
        self,
        tenant_id: str,
        user_id: str,
        space_id: str = "",
        env_type: str = "",
    ) -> None:
        """Drop the person's visible-skill allowlist so a failed load fails closed."""

        key = self._visible_skill_key(tenant_id, user_id, space_id, env_type)
        self._visible_skill_names.pop(key, None)

    def get_visible_skill_names(
        self,
        tenant_id: str | None,
        user_id: str | None,
        space_id: str = "",
        env_type: str = "",
    ) -> frozenset[str]:
        """The casefolded skill names this person may see here."""

        if not tenant_id or not user_id:
            return frozenset()
        key = self._visible_skill_key(tenant_id, user_id, space_id, env_type)
        return self._visible_skill_names.get(key, frozenset())

    def get_for_tenant(
        self,
        name: str,
        tenant_id: str | None,
    ) -> SkillConfig | None:
        """
        Resolve a skill by name, preferring tenant-specific definitions.

        Resolution order:
            1. Tenant-specific custom skill (if ``tenant_id`` is provided).
            2. Platform filesystem skill.

        Name matching is case-insensitive (exact match first, then
        ``casefold`` scan) so user-typed ``/Skill`` resolves to the
        configured casing.
        """

        if tenant_id:
            tenant_skill = self.get_tenant_skill(name, tenant_id)
            if tenant_skill is not None:
                return tenant_skill

        skill = self._skills.get(name)
        if skill is not None:
            return skill
        lowered = name.casefold()
        for key, candidate in self._skills.items():
            if key.casefold() == lowered:
                return candidate
        return None

    def get_all_for_tenant(
        self,
        tenant_id: str | None,
    ) -> list[SkillConfig]:
        """
        Return all platform skills plus tenant-specific custom skills.

        Tenant-specific skills with the same name as a platform skill take
        precedence in the returned list.
        """

        merged = dict(self._skills)

        if tenant_id:
            merged.update(self._custom_skills.get(tenant_id, {}))

        return list(merged.values())

    def get_active_for_tenant(
        self,
        tenant_id: str | None,
    ) -> list[SkillConfig]:
        """
        Return active skills for a tenant.
        """

        return [
            skill
            for skill in self.get_all_for_tenant(tenant_id)
            if skill.is_active
        ]

    def clear_custom_skills(
        self,
        tenant_id: str,
    ) -> None:
        """
        Remove all custom skills for a tenant.

        Useful during sync/testing or when refreshing tenant skills from
        the database.
        """

        if tenant_id in self._custom_skills:
            del self._custom_skills[tenant_id]
            logger.debug(
                "Cleared tenant skills for %s",
                tenant_id,
            )
