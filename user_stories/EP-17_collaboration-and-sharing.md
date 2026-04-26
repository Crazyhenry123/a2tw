# EP-17: Collaboration and Sharing

> Mapped to: User Requirement (Cross-cutting Collaboration)

---

## US-1701: Share Workspace with Colleagues

**Role:** End User
**Story:** As a Workspace owner, I want to invite other users to my Workspace with specific roles, so that I can collaborate with colleagues while controlling their level of access.

### Acceptance Criteria

1. Workspace owners can invite other users by email address or department, assigning one of the following roles:
   - **Viewer**: read-only access to Workspace resources (can browse but not modify)
   - **Contributor**: can add MOBs, configure Agents, and modify Workspace settings, but cannot delete the Workspace or manage sharing
   - **Co-owner**: full access equivalent to the original owner, including sharing and deletion rights
2. Invited users see the shared Workspace in their Workspace list, clearly labeled as "Shared" with their role indicated.
3. Workspace owners can modify or revoke a collaborator's role at any time; changes take effect immediately.
4. All sharing actions (invite, role change, revoke) are recorded in the Workspace audit log.
5. Users receive an in-app notification when they are invited to or removed from a shared Workspace.

### Technical Notes

- Sharing grants should be stored as a separate access-control table linked to the Workspace.
- Integrate with EP-16 data isolation: sharing creates an explicit grant that the isolation layer respects.

---

## US-1702: Transfer Resource Ownership

**Role:** End User
**Story:** As a resource owner, I want to transfer ownership of my Agents, MOBs, or Workspaces to another user, so that responsibility can shift when roles change.

### Acceptance Criteria

1. Users can initiate an ownership transfer for any Agent, MOB, or Workspace they own, specifying the recipient by email or user ID.
2. The transfer requires explicit acceptance by the recipient; a pending transfer can be cancelled by the initiator before acceptance.
3. Upon acceptance, all associated resources (child MOBs, Agents, credentials bindings, deployment configurations) and history (audit logs, version history) transfer to the new owner.
4. The original owner loses access to the transferred resource unless the new owner explicitly shares it back.
5. Transfer events are recorded in the audit log for both the initiator and recipient.

### Technical Notes

- Implement as a two-phase process: initiate (creates pending transfer record) and accept/reject.
- Credential secrets should be re-encrypted under the new owner's scope upon transfer.

---

## US-1703: Team-Based Workspace

**Role:** Department Administrator
**Story:** As a department administrator, I want to create team Workspaces owned by the department rather than an individual, so that the Workspace persists through employee departures and organizational changes.

### Acceptance Criteria

1. Department administrators can create Workspaces with ownership assigned to the department (team entity) rather than an individual user.
2. Team Workspaces survive individual employee departures; when a team member leaves, their access is revoked but the Workspace and its resources remain intact.
3. Multiple department members can be assigned roles (viewer, contributor, co-owner) within the team Workspace, following the same role model as US-1701.
4. Team Workspace ownership can be transferred to another department by a super administrator.
5. Team Workspaces are visually distinguished in the UI (e.g., team icon badge) from personal Workspaces.
