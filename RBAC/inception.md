The current RBAC system does not seem working well. I will need to set up a well architectured and robust RBAC system to support a 3-layered admin system for this enterprise agentic AI generation and management system.

## Global Admin
As global admin, I am in charge of all critical controls of this system at an enterprise level.
1. I must be able to set up global guardrails supported by Amazon Bedrock to by mandatorily applied to all AI systems managed by this application. 
2. I must be able to view all audit logs by owning the highest privilege with the SIEM system containing the audit logs. I need to receive findings from these audit logs .
3. I must have highest admin privilege to suspect/disable/enable any user global-wise. 
4. I must be able to build catalog of skills, MCPs, and other resources and authorize departments to use them according to department functions. 
5. I must be the only one to have the priviledge to assign department admins. 
6. I must have the priviledge to build and manage roles in this RBAC system and customize their priviledges. 
7. I must be able to set quota on department level for all resources like count of agents, KBs, workspaces, generated AI system, token of important LLM, etc. 

## Department Admin
As department admin, I am responsible for building, selecting, authorizing which resources authorized by the global admin can be applied by the department members. Also I will need to be able to build and approve common tools, knowledge bases, guardrails, and hardness requested by members. 
1. I must be able to set quota for each member on the resources, which also comply to the department quota. 
2. I must be able to select resources from global admin so members in the department can use it.
3. I must be able to suspect members temporarily for at most 48 hours. 
4. I must be able to build and approve common tools, knowledge bases, guardrails, and hardness then publish to department members. 

## Normal Users
1. I must have access to all resources authorized and selected by global admin and department admin. 
2. I must be able to build my own virtual assistant with authorized skills, MCPs, KBs and other tools. 
3. I must be able to build my own AI system with all authorized resources and my virtual assistants within the created workspace. 
4. I must be able to use expert agent in a workspace to mobilize all configured resources to generate the AI system and deploy it into AgentCore. 
5. I must be able to view logs and matrix from my own workspaces and AI systems. 
6. I must be able to view the definition of my defined resources including workspaces and virtual assistance in the format of markdown on the UI. 