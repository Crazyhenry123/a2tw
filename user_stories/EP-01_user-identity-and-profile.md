# EP-01: User Identity and Profile

> Mapped to: User Requirement #1

---

## US-0101: Parse Department and Job Title from Login Information

**Role:** End User
**Story:** As an enterprise employee, I want the system to automatically parse my department and job title upon login, so that the system can provide personalized features and resources based on my organizational role.

### Acceptance Criteria

1. After the user logs in via enterprise SSO/identity authentication, the system automatically retrieves department and job title attributes from the Identity Provider (IdP).
2. If the IdP does not return department/job title fields, the system prompts the user to manually provide them and saves them to the user profile.
3. The parsed department and job title information is globally available during the user session for subsequent permission and resource filtering.

### Technical Notes

- Integrate with enterprise identity authentication systems (e.g., AWS IAM Identity Center / SAML / OIDC).
- Department and job title mapping can be implemented via SCIM or custom attribute mapping.

---

## US-0102: View Personal Profile Page

**Role:** End User
**Story:** As an enterprise employee, I want to view my personal profile in the system — including name, department, job title, avatar, etc. — so that I can confirm the system has correctly identified me.

### Acceptance Criteria

1. The Profile page displays: user name, email, department, job title, avatar.
2. Users can edit their avatar and display name (department and job title are organization-managed and cannot be self-modified).
3. Profile page load time does not exceed 2 seconds.
4. The page has responsive layout for both mobile and desktop.

---

## US-0103: Edit Personal Profile Basic Information

**Role:** End User
**Story:** As an enterprise employee, I want to modify my editable information such as display name and avatar, so that I can personalize my experience.

### Acceptance Criteria

1. Users can modify display name and avatar.
2. Avatar supports image upload (JPG/PNG, max 2MB).
3. Changes take effect immediately without page refresh.
4. Restricted fields (department, job title, email) are displayed as read-only with a note indicating they are managed by administrators.
