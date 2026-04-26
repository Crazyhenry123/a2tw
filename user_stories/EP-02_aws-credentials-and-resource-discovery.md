# EP-02: AWS Credentials and Resource Discovery

> Mapped to: User Requirement #2

---

## US-0201: Configure AWS Security Credentials

**Role:** End User
**Story:** As an enterprise employee, I want to quickly configure my AWS security credentials (Access Key / Secret Key / Session Token) in the system, so that the system can access AWS resources on my behalf.

### Acceptance Criteria

1. Provide a form to input AWS Access Key ID, Secret Access Key, and an optional Session Token.
2. Support AWS Region selection.
3. Perform frontend validation on credential format before submission (e.g., AKIA prefix check).
4. After submission, the system calls AWS STS `GetCallerIdentity` to verify credential validity and returns a success/failure message.
5. After credentials are saved, the input interface only displays the last four characters of the key — full credentials cannot be displayed back.

### Technical Notes

- All credential transmission uses HTTPS encryption end-to-end.
- Backend stores credentials encrypted using AWS KMS or Secrets Manager — plaintext storage is prohibited.

---

## US-0202: Secure Storage of AWS Credentials

**Role:** End User
**Story:** As an enterprise employee, I want my AWS credentials to be encrypted and stored securely, so that credential leakage risks are prevented.

### Acceptance Criteria

1. Credentials are encrypted using AWS KMS envelope encryption before storage — no plaintext credentials exist in the database.
2. Credential access logs are fully recorded (who accessed which credential and when).
3. Support credential rotation: users can update credentials, and old credentials are immediately invalidated.
4. Users can delete saved credentials at any time; deletion is irreversible.
5. Administrators cannot view users' plaintext credentials.

---

## US-0203: Resolve Available AWS Resources Based on Permissions

**Role:** End User
**Story:** As an enterprise employee, I want the system to automatically scan and list my accessible resources after credential verification, so that I can understand what resources are available for building AI systems.

### Acceptance Criteria

1. After credential verification passes, the system automatically scans and lists the following available resources:
   - **S3 Buckets**: bucket name, Region, access level (read/write)
   - **Database Resources**: RDS instances, DynamoDB tables
   - **Big Data Resources**: Glue Data Catalog, Athena query engine
   - **Bedrock Models**: list of available foundation models and their model IDs
2. Resource list is displayed grouped by category, with search and filtering support.
3. Resources without permission are not shown in the list.
4. The resource scanning process has a progress indicator to prevent user wait anxiety.
5. Support manual refresh of the resource list.

---

## US-0204: View Available Bedrock Models

**Role:** End User
**Story:** As an enterprise employee, I want to clearly see the Amazon Bedrock models available under my AWS account, so that I can later select appropriate foundation models for AI Agents.

### Acceptance Criteria

1. Display available models with: name, provider (Anthropic / Amazon / Meta, etc.), model ID, supported capabilities (text/image/embedding).
2. Annotate model pricing information (per input/output token billing).
3. Annotate model Region availability.
4. Unavailable models are grayed out, with hover tooltips explaining the reason (e.g., model access not enabled).
