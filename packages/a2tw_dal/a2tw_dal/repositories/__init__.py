"""
Unified DAL — Repository exports.

Each repository extends BaseRepository[T] with domain-specific query methods.
Import individual repositories or pull them all from this package.
"""
from __future__ import annotations

# Identity & Access
from .identity import UserRepository, RoleRepository, QuotaRepository

# Agent Management
from .agents import AgentRepository, AgentHarnessRepository, AgentTemplateRepository

# Skill Registry
from .skills import SkillRepository, SkillVersionRepository, SkillApprovalRepository

# MOB Orchestration
from .mobs import MOBRepository, MOBMemberRepository, MOBConfigRepository

# Workspace
from .workspaces import (
    WorkspaceRepository,
    WorkspaceMOBRepository,
    WorkspaceConfigRepository,
)

# System Generator
from .generator import GenerationSessionRepository, SystemProposalRepository

# Guardrails
from .guardrails import (
    GuardrailConfigRepository,
    GuardrailTemplateRepository,
    GuardrailViolationRepository,
)

# Knowledge Base
from .knowledge import KnowledgeBaseRepository

# Admin & Governance
from .governance import (
    IAMPolicyTemplateRepository,
    ScanResultRepository,
    ScanFindingRepository,
    PermissionRequestRepository,
    ComplianceScoreRepository,
)

__all__ = [
    # Identity
    "UserRepository",
    "RoleRepository",
    "QuotaRepository",
    # Agents
    "AgentRepository",
    "AgentHarnessRepository",
    "AgentTemplateRepository",
    # Skills
    "SkillRepository",
    "SkillVersionRepository",
    "SkillApprovalRepository",
    # MOBs
    "MOBRepository",
    "MOBMemberRepository",
    "MOBConfigRepository",
    # Workspaces
    "WorkspaceRepository",
    "WorkspaceMOBRepository",
    "WorkspaceConfigRepository",
    # Generator
    "GenerationSessionRepository",
    "SystemProposalRepository",
    # Guardrails
    "GuardrailConfigRepository",
    "GuardrailTemplateRepository",
    "GuardrailViolationRepository",
    # Knowledge
    "KnowledgeBaseRepository",
    # Governance
    "IAMPolicyTemplateRepository",
    "ScanResultRepository",
    "ScanFindingRepository",
    "PermissionRequestRepository",
    "ComplianceScoreRepository",
]
