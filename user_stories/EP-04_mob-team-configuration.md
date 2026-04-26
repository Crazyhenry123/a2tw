# EP-04: MOB Team Configuration

> Mapped to: User Requirement #5
> MOB (Multi-agent Organization Block): The multi-Agent collaboration group concept from the AIDLC paradigm

---

## US-0401: Create MOB Team

**Role:** End User
**Story:** As an enterprise employee, I want to assemble multiple personal AI assistants into a MOB team, so that they can collaborate to complete specific work tasks.

### Acceptance Criteria

1. Provide a MOB creation wizard including:
   - Team name, description, target task description
   - Select member Agents from the "My Assistants" list
   - Define collaboration relationships between Agents (e.g., serial pipeline, parallel collaboration, supervisor-executor hierarchy)
2. A MOB must contain at least 2 Agents.
3. After creation, the MOB appears in the "My Teams" list.
4. Agents within a MOB can be reused (the same Agent can belong to multiple MOBs).

---

## US-0402: Configure Knowledge Base for MOB

**Role:** End User
**Story:** As an enterprise employee, I want to provide dedicated knowledge bases for my MOB team as needed, so that Agents in the team can execute tasks based on specific domain knowledge.

### Acceptance Criteria

1. Support associating the following knowledge base sources with a MOB:
   - Documents from S3 buckets (PDF/Word/TXT/Markdown)
   - Amazon Bedrock Knowledge Base (existing knowledge base ID)
   - Manually uploaded documents
2. After knowledge base association, all Agents in the MOB can access it via RAG retrieval.
3. Support setting knowledge base access permissions (specific Agents only / all members).
4. Support manually triggering re-indexing after knowledge base content changes.
5. Display knowledge base document count, index status, and last update time.

---

## US-0403: Configure State Management Memory for MOB

**Role:** End User
**Story:** As an enterprise employee, I want to configure shared state management (Memory) for my MOB team, so that the team can maintain context consistency when executing multi-step tasks.

### Acceptance Criteria

1. Memory configuration options include:
   - **Short-term Memory**: task session-level context cache, cleared after task completion
   - **Long-term Memory**: cross-task persistent knowledge and experience, supports manual cleanup
   - **Shared Blackboard**: a public state area readable and writable by all team members
2. Configurable maximum Memory capacity (token count).
3. View current Memory usage and content summary.
4. Support manual Memory clearing.

---

## US-0404: Configure Tool Sandbox for MOB

**Role:** End User
**Story:** As an enterprise employee, I want to configure tool sandbox environments for my MOB team, so that Agents can execute code and invoke tools in a secure, isolated environment.

### Acceptance Criteria

1. Sandbox configuration includes:
   - Available tool whitelist (selected from the global tool library)
   - Resource limits (CPU, memory, execution time cap)
   - Network access policy (allow/deny external network access, allowed domain whitelist)
   - File system permissions (readable/writable path scope)
2. Sandbox environments are mutually isolated — different MOBs' sandboxes do not affect each other.
3. All operations executed within the sandbox have audit logs.
4. Sandbox anomalies (e.g., resource limit exceeded) automatically terminate execution and notify the user.

---

## US-0405: Configure Harness Settings for MOB

**Role:** End User
**Story:** As an enterprise employee, I want to set global Harness (error correction mechanisms and behavioral boundaries) for the entire MOB team, so that the team's overall behavior is controllable.

### Acceptance Criteria

1. MOB-level Harness configuration includes:
   - **Error Correction Mechanism**: Agent output validation rules, retry strategy for non-compliant output, human review trigger conditions
   - **Behavioral Boundaries**: prohibited operations, maximum consecutive error tolerance count
   - **Escalation Strategy**: automatically pause and notify user after consecutive failures
   - **Collaboration Rules**: inter-Agent communication format standards, deadlock detection and timeout
2. MOB-level Harness takes priority over individual Agent Harness (MOB-level prevails in case of conflicts).
3. Support importing/exporting Harness configuration templates.
