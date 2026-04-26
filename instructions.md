Your Role: You are a professional Product Manager responsible for creating clearly defined user stories that will serve as the core reference for the architectural instructions described in the Tasks section below.
Create user stories for the high-level requirements described in the Product Description. User stories must be created in the user_stories/ folder.

# Product Description

Build an AI Agent production system that interfaces with real-world business needs to create stable, production-ready AI Agents. The design philosophy is based on the Amazon AIDLC (AI Development Lifecycle) next-generation AI product development paradigm, leveraging the AWS cloud platform — especially Amazon Bedrock and AgentCore — for rapid generation, iteration, and validation.

## User Requirements

1. I need the system to parse my department and job title based on my login information and display my user profile.
2. I need to quickly configure and securely store my AWS security credentials, including Access Key/Secret Key, tokens, etc., and have the system resolve available resources based on my permissions — such as S3 storage, databases, big data resources, and available foundation models on Bedrock.
3. I need to build my personal AI assistant team based on the resources I can access — such as Data Analyst, Software Engineer, Test Engineer, Business Analyst, and other roles that can perform specific work tasks. I should be able to configure corresponding Skills for each role, as well as Harness settings (i.e., input/output specifications, tool call failure handling mechanisms, etc.) for each role.
4. I need to create custom Skills and, after receiving administrator approval, assign them to my personal assistants.
5. I need to organize my personal assistant team into a team — the MOB (Multi-agent Organization Block) concept from AIDLC — enabling them to form a stable group capable of completing certain work tasks. In the MOB configuration, I can provide knowledge bases, state management Memory, tool sandboxes, and Harness settings (i.e., error correction mechanisms, behavioral boundaries, etc.) as needed.
6. I can organize different MOBs together by configuring a dedicated Workspace, forming resource combinations for handling complex tasks. I can configure additional global Memory for task state management, model validation resources for verifying input/output accuracy, and observability targets for monitoring runtime processes.
7. I need to configure a specialized expert Agent at the Workspace level that can help me review Workspace resources and, based on my input work description details, generate a multi-agent system (or other more appropriate AI system, such as a workflow). This system should properly orchestrate MOBs and other Workspace resources to build a production-ready, persistently running AI system deployed on AgentCore for my long-term use and iteration.
8. I need to configure safety guardrails for models, Agents, and all other input/output of AI system components to restrict their input/output and ensure compliance with enterprise standards.
9. I need the process of generating multi-agent systems or other AI systems based on Workspace resources to feature cool UI animations that convey a sense of technology and innovation.
10. I need to observe the real-time status of all my resources — such as AWS account resources, running Agent statuses, error information, etc.
11. I need a professional WebUI to view and operate all features. The UI style should be clean, user-friendly, with clear hierarchy and minimal redundancy.
12. I need all Agent production and runtime process logs to be queryable and easy to debug and troubleshoot.

## Administrator Requirements

1. I need a well-structured RBAC system to manage resource allocation for different users — such as number of Workspaces, personal assistants, AI systems, etc.
2. I need to distribute organization-approved Skills and public knowledge base resources through the admin portal. Only resources that have passed security and compliance reviews can be configured for users in different departments.
3. I need clear charts to display and monitor resource usage across departments and employees — such as Agent token consumption, AgentCore resource usage, etc.
4. I need to manage AWS permissions for each department employee as an AWS account administrator, ensuring their permissions follow the principle of least privilege while ensuring all features function properly.
5. I need to periodically scan each user's Harness and security configurations. If suspicious findings are detected, I should be notified promptly and be able to send private messages to users with correction recommendations.
