-- =============================================================================
-- Agent2TheWorld Demo Seed Data
-- 50 users, 3 departments, fully connected resource graph
-- All IDs use d0000000- prefix for easy purge
-- Run: psql -f scripts/seed-demo-data.sql  OR  via ECS run-task
-- Purge: psql -f scripts/purge-demo-data.sql
-- =============================================================================
BEGIN;

-- =========================================================================
-- 1. USERS (50 across 3 departments)
-- =========================================================================
-- Roles: superadmin=00...10, dept_admin=00...11, user=00...12, readonly=00...13

INSERT INTO identity.users (id, cognito_sub, email, display_name, department, job_title, role_id, status) VALUES
-- Engineering (20)
('d0000000-0000-0000-0001-000000000001', 'demo-eng-admin', 'eng-admin@example.com', 'Sarah Zhang', 'Engineering', 'Engineering Director', '00000000-0000-0000-0000-000000000011', 'active'),
('d0000000-0000-0000-0001-000000000002', 'demo-alice', 'alice.chen@example.com', 'Alice Chen', 'Engineering', 'Sr Software Engineer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000003', 'demo-bob', 'bob.kumar@example.com', 'Bob Kumar', 'Engineering', 'ML Engineer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000004', 'demo-carol', 'carol.jones@example.com', 'Carol Jones', 'Engineering', 'DevOps Engineer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000005', 'demo-dan', 'dan.wright@example.com', 'Dan Wright', 'Engineering', 'QA Lead', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000006', 'demo-emily', 'emily.zhao@example.com', 'Emily Zhao', 'Engineering', 'Security Engineer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000007', 'demo-frank', 'frank.miller@example.com', 'Frank Miller', 'Engineering', 'Frontend Developer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000008', 'demo-grace', 'grace.liu@example.com', 'Grace Liu', 'Engineering', 'Backend Developer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000009', 'demo-henry', 'henry.patel@example.com', 'Henry Patel', 'Engineering', 'SRE', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000010', 'demo-iris', 'iris.nakamura@example.com', 'Iris Nakamura', 'Engineering', 'Platform Engineer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000011', 'demo-jake', 'jake.brown@example.com', 'Jake Brown', 'Engineering', 'Software Engineer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000012', 'demo-kate', 'kate.garcia@example.com', 'Kate Garcia', 'Engineering', 'Software Engineer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000013', 'demo-liam', 'liam.oconnor@example.com', 'Liam O''Connor', 'Engineering', 'Data Engineer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000014', 'demo-mia', 'mia.johnson@example.com', 'Mia Johnson', 'Engineering', 'Test Automation Engineer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000015', 'demo-noah', 'noah.kim@example.com', 'Noah Kim', 'Engineering', 'Cloud Architect', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000016', 'demo-olivia', 'olivia.wang@example.com', 'Olivia Wang', 'Engineering', 'API Developer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000017', 'demo-peter', 'peter.singh@example.com', 'Peter Singh', 'Engineering', 'Mobile Developer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000018', 'demo-quinn', 'quinn.taylor@example.com', 'Quinn Taylor', 'Engineering', 'Tech Lead', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000019', 'demo-rachel', 'rachel.martinez@example.com', 'Rachel Martinez', 'Engineering', 'Jr Developer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0001-000000000020', 'demo-sam', 'sam.thompson@example.com', 'Sam Thompson', 'Engineering', 'Intern', '00000000-0000-0000-0000-000000000013', 'active'),
-- Analytics (16)
('d0000000-0000-0000-0002-000000000001', 'demo-analytics-admin', 'analytics-admin@example.com', 'David Park', 'Analytics', 'Analytics Director', '00000000-0000-0000-0000-000000000011', 'active'),
('d0000000-0000-0000-0002-000000000002', 'demo-emma', 'emma.wilson@example.com', 'Emma Wilson', 'Analytics', 'Sr Data Analyst', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000003', 'demo-fiona', 'fiona.chen@example.com', 'Fiona Chen', 'Analytics', 'Data Scientist', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000004', 'demo-george', 'george.adams@example.com', 'George Adams', 'Analytics', 'BI Analyst', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000005', 'demo-hannah', 'hannah.ross@example.com', 'Hannah Ross', 'Analytics', 'Data Engineer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000006', 'demo-ivan', 'ivan.petrov@example.com', 'Ivan Petrov', 'Analytics', 'Research Analyst', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000007', 'demo-julia', 'julia.foster@example.com', 'Julia Foster', 'Analytics', 'Statistician', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000008', 'demo-kevin', 'kevin.nguyen@example.com', 'Kevin Nguyen', 'Analytics', 'Data Analyst', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000009', 'demo-laura', 'laura.diaz@example.com', 'Laura Diaz', 'Analytics', 'ML Researcher', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000010', 'demo-marcus', 'marcus.hall@example.com', 'Marcus Hall', 'Analytics', 'Analytics Engineer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000011', 'demo-nina', 'nina.scott@example.com', 'Nina Scott', 'Analytics', 'Product Analyst', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000012', 'demo-oscar', 'oscar.lee@example.com', 'Oscar Lee', 'Analytics', 'Data Visualization Specialist', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000013', 'demo-priya', 'priya.sharma@example.com', 'Priya Sharma', 'Analytics', 'Business Intelligence Developer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000014', 'demo-ryan', 'ryan.clark@example.com', 'Ryan Clark', 'Analytics', 'Jr Data Analyst', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000015', 'demo-sophia', 'sophia.white@example.com', 'Sophia White', 'Analytics', 'Data Quality Analyst', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0002-000000000016', 'demo-tom', 'tom.jackson@example.com', 'Tom Jackson', 'Analytics', 'Intern', '00000000-0000-0000-0000-000000000013', 'active'),
-- Operations (14)
('d0000000-0000-0000-0003-000000000001', 'demo-ops-admin', 'ops-admin@example.com', 'Maria Santos', 'Operations', 'Operations Director', '00000000-0000-0000-0000-000000000011', 'active'),
('d0000000-0000-0000-0003-000000000002', 'demo-james', 'james.lee@example.com', 'James Lee', 'Operations', 'Support Lead', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0003-000000000003', 'demo-kelly', 'kelly.robinson@example.com', 'Kelly Robinson', 'Operations', 'Support Agent', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0003-000000000004', 'demo-lucas', 'lucas.martinez@example.com', 'Lucas Martinez', 'Operations', 'Support Agent', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0003-000000000005', 'demo-maya', 'maya.anderson@example.com', 'Maya Anderson', 'Operations', 'HR Specialist', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0003-000000000006', 'demo-nathan', 'nathan.davis@example.com', 'Nathan Davis', 'Operations', 'HR Coordinator', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0003-000000000007', 'demo-olivia2', 'olivia.moore@example.com', 'Olivia Moore', 'Operations', 'Procurement Manager', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0003-000000000008', 'demo-paul', 'paul.harris@example.com', 'Paul Harris', 'Operations', 'Procurement Analyst', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0003-000000000009', 'demo-quinn2', 'quinn.baker@example.com', 'Quinn Baker', 'Operations', 'Compliance Officer', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0003-000000000010', 'demo-rosa', 'rosa.garcia@example.com', 'Rosa Garcia', 'Operations', 'Compliance Analyst', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0003-000000000011', 'demo-steve', 'steve.wilson@example.com', 'Steve Wilson', 'Operations', 'Operations Analyst', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0003-000000000012', 'demo-tina', 'tina.young@example.com', 'Tina Young', 'Operations', 'Customer Success Manager', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0003-000000000013', 'demo-uma', 'uma.patel@example.com', 'Uma Patel', 'Operations', 'Facilities Coordinator', '00000000-0000-0000-0000-000000000012', 'active'),
('d0000000-0000-0000-0003-000000000014', 'demo-vic', 'vic.thomas@example.com', 'Vic Thomas', 'Operations', 'Intern', '00000000-0000-0000-0000-000000000013', 'active')
ON CONFLICT (cognito_sub) DO NOTHING;

-- =========================================================================
-- 2. SKILLS — now pulled from real registries (Anthropic skills repo + MCP registries)
-- Mock skills removed. Use /admin/skill-registry and /admin/mcp-registry to import.
-- =========================================================================
-- (No seed skills — import real skills from admin portal)
-- INSERT INTO skills.skills — REMOVED: mock skills replaced by real registry imports
-- See /admin/skill-registry (Anthropic skills) and /admin/mcp-registry (MCP servers)
/*
('d0000000-0000-0000-0010-000000000001', 'web_search', 'Search the web using Brave/Google API for real-time information retrieval', 'integration', 'tool_invocation'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{data_analyst,business_analyst,custom}'),
('d0000000-0000-0000-0010-000000000002', 'code_writer', 'Generate production-quality code in Python, JavaScript, SQL, and more', 'development', 'code_execution'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{software_engineer,data_analyst,custom}'),
('d0000000-0000-0000-0010-000000000003', 'code_reviewer', 'Perform static analysis and LLM-powered code review with security checks', 'development', 'composite'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{software_engineer,test_engineer,custom}'),
('d0000000-0000-0000-0010-000000000004', 'sql_query', 'Execute SQL queries against connected PostgreSQL, MySQL, and DynamoDB databases', 'data', 'tool_invocation'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'internal'::skills.skill_security_level, 'published'::skills.skill_status, '{data_analyst,software_engineer,custom}'),
('d0000000-0000-0000-0010-000000000005', 'chart_generator', 'Create data visualizations using matplotlib, plotly, and D3.js', 'visualization', 'code_execution'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{data_analyst,business_analyst,custom}'),
('d0000000-0000-0000-0010-000000000006', 'document_reader', 'Extract structured text from PDF, DOCX, XLSX, and image files', 'extraction', 'tool_invocation'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{data_analyst,business_analyst,custom}'),
('d0000000-0000-0000-0010-000000000007', 'summarizer', 'Condense long documents, reports, and conversations into key points', 'analysis', 'knowledge_retrieval'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{data_analyst,business_analyst,custom}'),
('d0000000-0000-0000-0010-000000000008', 'sentiment_analyzer', 'Classify sentiment and emotion in text data with confidence scores', 'analysis', 'knowledge_retrieval'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{data_analyst,business_analyst,custom}'),
('d0000000-0000-0000-0010-000000000009', 'email_drafter', 'Compose professional emails with appropriate tone and formatting', 'communication', 'composite'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{business_analyst,custom}'),
('d0000000-0000-0000-0010-000000000010', 'ticket_classifier', 'Categorize support tickets by priority, category, and routing destination', 'support', 'knowledge_retrieval'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{business_analyst,custom}'),
('d0000000-0000-0000-0010-000000000011', 'data_profiler', 'Generate statistical profiles of datasets including distributions and anomalies', 'data', 'code_execution'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{data_analyst,custom}'),
('d0000000-0000-0000-0010-000000000012', 'test_generator', 'Generate unit, integration, and E2E tests from code or specifications', 'development', 'code_execution'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{test_engineer,software_engineer,custom}'),
('d0000000-0000-0000-0010-000000000013', 'ci_trigger', 'Trigger and monitor CI/CD pipeline runs on GitHub Actions, Jenkins, or CodePipeline', 'devops', 'tool_invocation'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'internal'::skills.skill_security_level, 'published'::skills.skill_status, '{software_engineer,custom}'),
('d0000000-0000-0000-0010-000000000014', 'knowledge_search', 'RAG retrieval from connected Bedrock Knowledge Bases and document stores', 'retrieval', 'knowledge_retrieval'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{data_analyst,business_analyst,custom}'),
('d0000000-0000-0000-0010-000000000015', 'calculator', 'Perform mathematical computations, unit conversions, and financial calculations', 'utility', 'tool_invocation'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{data_analyst,business_analyst,custom}'),
('d0000000-0000-0000-0010-000000000016', 'file_manager', 'Read, write, and manage files in S3 buckets and local storage', 'storage', 'tool_invocation'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'internal'::skills.skill_security_level, 'published'::skills.skill_status, '{software_engineer,data_analyst,custom}'),
('d0000000-0000-0000-0010-000000000017', 'api_caller', 'Make HTTP requests to external REST APIs with auth and retry handling', 'integration', 'tool_invocation'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'internal'::skills.skill_security_level, 'published'::skills.skill_status, '{software_engineer,custom}'),
('d0000000-0000-0000-0010-000000000018', 'translation', 'Translate text between 50+ languages with context-aware accuracy', 'communication', 'knowledge_retrieval'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{business_analyst,custom}'),
('d0000000-0000-0000-0010-000000000019', 'ocr_reader', 'Extract text from scanned documents and images using OCR', 'extraction', 'tool_invocation'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'public'::skills.skill_security_level, 'published'::skills.skill_status, '{data_analyst,business_analyst,custom}'),
('d0000000-0000-0000-0010-000000000020', 'scheduler', 'Schedule and manage recurring tasks with cron-like expressions', 'automation', 'tool_invocation'::skills.skill_type, 'system'::skills.skill_source, '00000000-0000-0000-0000-000000000100', 'internal'::skills.skill_security_level, 'published'::skills.skill_status, '{software_engineer,custom}'),
-- User-created skills (Engineering)
('d0000000-0000-0000-0010-000000000021', 'custom_linter', 'Custom code linting rules for company coding standards', 'development', 'code_execution'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0001-000000000002', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{software_engineer}'),
('d0000000-0000-0000-0010-000000000022', 'security_scanner', 'OWASP Top 10 vulnerability scanner for web applications', 'security', 'composite'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0001-000000000006', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{software_engineer,test_engineer}'),
('d0000000-0000-0000-0010-000000000023', 'load_tester', 'Generate and execute load test scenarios with k6', 'testing', 'code_execution'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0001-000000000005', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{test_engineer}'),
('d0000000-0000-0000-0010-000000000024', 'git_diff_analyzer', 'Analyze git diffs for breaking changes and migration needs', 'development', 'tool_invocation'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0001-000000000018', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{software_engineer}'),
('d0000000-0000-0000-0010-000000000025', 'docker_builder', 'Build optimized Docker images with multi-stage builds', 'devops', 'code_execution'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0001-000000000004', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{software_engineer}'),
('d0000000-0000-0000-0010-000000000026', 'terraform_validator', 'Validate Terraform plans and check for security misconfigurations', 'devops', 'composite'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0001-000000000015', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{software_engineer}'),
-- User-created skills (Analytics)
('d0000000-0000-0000-0010-000000000027', 'csv_parser', 'Parse and validate CSV/TSV files with schema inference', 'data', 'tool_invocation'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0002-000000000002', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{data_analyst}'),
('d0000000-0000-0000-0010-000000000028', 'pivot_table', 'Create pivot tables and cross-tabulations from datasets', 'analysis', 'code_execution'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0002-000000000004', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{data_analyst}'),
('d0000000-0000-0000-0010-000000000029', 'regression_model', 'Fit linear and logistic regression models with diagnostics', 'ml', 'code_execution'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0002-000000000003', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{data_analyst}'),
('d0000000-0000-0000-0010-000000000030', 'forecast_engine', 'Time series forecasting using ARIMA, Prophet, and neural models', 'ml', 'code_execution'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0002-000000000003', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{data_analyst}'),
('d0000000-0000-0000-0010-000000000031', 'funnel_analyzer', 'Analyze conversion funnels with drop-off detection', 'analysis', 'code_execution'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0002-000000000011', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{data_analyst,business_analyst}'),
('d0000000-0000-0000-0010-000000000032', 'cohort_builder', 'Build user cohorts for retention and behavior analysis', 'analysis', 'code_execution'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0002-000000000009', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{data_analyst}'),
-- User-created skills (Operations)
('d0000000-0000-0000-0010-000000000033', 'sla_tracker', 'Track and alert on SLA compliance metrics', 'support', 'tool_invocation'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0003-000000000002', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{business_analyst,custom}'),
('d0000000-0000-0000-0010-000000000034', 'escalation_router', 'Route escalations to the right team based on issue type and severity', 'support', 'knowledge_retrieval'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0003-000000000002', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{custom}'),
('d0000000-0000-0000-0010-000000000035', 'faq_matcher', 'Match customer questions to FAQ entries using semantic search', 'support', 'knowledge_retrieval'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0003-000000000003', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{custom}'),
('d0000000-0000-0000-0010-000000000036', 'onboarding_checklist', 'Generate and track employee onboarding task lists', 'hr', 'composite'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0003-000000000005', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{custom}'),
('d0000000-0000-0000-0010-000000000037', 'vendor_scorer', 'Score vendors using weighted criteria evaluation', 'procurement', 'code_execution'::skills.skill_type, 'user'::skills.skill_source, 'd0000000-0000-0000-0003-000000000007', 'internal'::skills.skill_security_level, 'approved'::skills.skill_status, '{business_analyst,custom}')
ON CONFLICT (id) DO NOTHING;
*/

-- =========================================================================
-- 3. AGENTS (65 total) + HARNESSES + SKILL BINDINGS
-- =========================================================================

-- Engineering Agents (30)
INSERT INTO agents.agents (id, user_id, name, description, role_type, model_id, system_prompt, status) VALUES
('d0000000-0000-0000-0020-000000000001', 'd0000000-0000-0000-0001-000000000002', 'Code Reviewer Alpha', 'Reviews pull requests for bugs, style, and security issues', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'You are a senior code reviewer. Analyze code for bugs, security vulnerabilities, and style violations.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000002', 'd0000000-0000-0000-0001-000000000002', 'Test Generator', 'Generates comprehensive test suites from code', 'test_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'You generate unit and integration tests. Cover edge cases and error paths.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000003', 'd0000000-0000-0000-0001-000000000004', 'Deploy Bot', 'Manages CI/CD pipeline triggers and monitoring', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'You manage deployments. Trigger pipelines, check status, and report results.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000004', 'd0000000-0000-0000-0001-000000000004', 'Pipeline Monitor', 'Monitors build pipelines and alerts on failures', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Monitor CI/CD pipelines. Alert on failures with root cause analysis.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000005', 'd0000000-0000-0000-0001-000000000006', 'Security Scanner', 'Scans code for OWASP Top 10 vulnerabilities', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'You are a security analyst. Scan code for vulnerabilities and suggest fixes.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000006', 'd0000000-0000-0000-0001-000000000006', 'Dependency Auditor', 'Checks dependencies for known CVEs', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Audit package dependencies for known security vulnerabilities.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000007', 'd0000000-0000-0000-0001-000000000006', 'Config Validator', 'Validates infrastructure configs for security', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Review infrastructure configs (Terraform, K8s) for security misconfigurations.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000008', 'd0000000-0000-0000-0001-000000000008', 'Doc Writer', 'Generates API documentation from code', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Generate clear API documentation from source code and comments.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000009', 'd0000000-0000-0000-0001-000000000008', 'Code Summarizer', 'Summarizes complex code modules', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Summarize code modules in plain English for documentation.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000010', 'd0000000-0000-0000-0001-000000000005', 'Bug Triage Lead', 'Routes and prioritizes incoming bug reports', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'You are a bug triage supervisor. Classify, prioritize, and route bug reports.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000011', 'd0000000-0000-0000-0001-000000000005', 'Repro Builder', 'Creates minimal reproduction steps for bugs', 'test_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Create minimal reproduction steps from bug reports.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000012', 'd0000000-0000-0000-0001-000000000005', 'Fix Suggester', 'Suggests code fixes for reported bugs', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Analyze bugs and suggest code fixes with explanations.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000013', 'd0000000-0000-0000-0001-000000000003', 'ML Trainer', 'Trains and evaluates ML models', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'You train ML models. Select features, tune hyperparameters, and evaluate results.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000014', 'd0000000-0000-0000-0001-000000000003', 'Data Preprocessor', 'Cleans and preprocesses datasets for ML', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Clean and preprocess raw data for ML training.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000015', 'd0000000-0000-0000-0001-000000000003', 'Model Evaluator', 'Evaluates ML model performance', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Evaluate ML models with metrics, visualizations, and recommendations.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000016', 'd0000000-0000-0000-0001-000000000009', 'Infra Monitor', 'Monitors infrastructure health metrics', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Monitor infrastructure metrics and alert on anomalies.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000017', 'd0000000-0000-0000-0001-000000000009', 'Alert Responder', 'Responds to infrastructure alerts with runbook actions', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Respond to alerts by executing runbook procedures.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000018', 'd0000000-0000-0000-0001-000000000018', 'Release Coordinator', 'Coordinates release processes', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Coordinate release processes: changelog, approvals, deployment.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000019', 'd0000000-0000-0000-0001-000000000018', 'Changelog Generator', 'Generates changelogs from git history', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Generate changelogs from git commits and PRs.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000020', 'd0000000-0000-0000-0001-000000000018', 'Rollback Manager', 'Manages deployment rollbacks', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Manage rollbacks: detect failures, trigger rollback, verify recovery.', 'ready'::agents.agent_status),
-- Extra engineering agents for variety
('d0000000-0000-0000-0020-000000000021', 'd0000000-0000-0000-0001-000000000007', 'UI Component Generator', 'Generates React components from designs', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Generate React TypeScript components from design specifications.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000022', 'd0000000-0000-0000-0001-000000000010', 'API Gateway Config', 'Configures API gateway routes and policies', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Configure API gateway routes, rate limits, and auth policies.', 'draft'::agents.agent_status),
('d0000000-0000-0000-0020-000000000023', 'd0000000-0000-0000-0001-000000000011', 'Database Migrator', 'Generates and validates DB migrations', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Generate safe database migration scripts with rollback plans.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000024', 'd0000000-0000-0000-0001-000000000012', 'Refactor Assistant', 'Suggests code refactoring improvements', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Identify refactoring opportunities and suggest improvements.', 'draft'::agents.agent_status),
('d0000000-0000-0000-0020-000000000025', 'd0000000-0000-0000-0001-000000000013', 'ETL Builder', 'Builds data extraction and transformation pipelines', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Design and build ETL pipelines for data warehousing.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000026', 'd0000000-0000-0000-0001-000000000014', 'Regression Tester', 'Runs regression test suites', 'test_engineer'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Execute regression test suites and report failures.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000027', 'd0000000-0000-0000-0001-000000000015', 'Cost Optimizer', 'Optimizes cloud infrastructure costs', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Analyze AWS resource usage and recommend cost optimizations.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000028', 'd0000000-0000-0000-0001-000000000016', 'API Tester', 'Tests API endpoints automatically', 'test_engineer'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Generate and execute API tests with assertions.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000029', 'd0000000-0000-0000-0001-000000000017', 'Performance Profiler', 'Profiles application performance', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Profile application performance and identify bottlenecks.', 'draft'::agents.agent_status),
('d0000000-0000-0000-0020-000000000030', 'd0000000-0000-0000-0001-000000000019', 'Code Formatter', 'Formats and standardizes code style', 'software_engineer'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Format code according to team style guidelines.', 'ready'::agents.agent_status),
-- Analytics Agents (20)
('d0000000-0000-0000-0020-000000000031', 'd0000000-0000-0000-0002-000000000002', 'Sales Analyst', 'Analyzes sales data and generates insights', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Analyze sales data. Identify trends, anomalies, and growth opportunities.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000032', 'd0000000-0000-0000-0002-000000000002', 'Report Builder', 'Builds formatted reports from analysis results', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Build well-formatted reports with charts, tables, and executive summaries.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000033', 'd0000000-0000-0000-0002-000000000002', 'Dashboard Designer', 'Creates interactive dashboard specifications', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Design interactive dashboards with the right KPIs and visualizations.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000034', 'd0000000-0000-0000-0002-000000000003', 'Predictive Modeler', 'Builds predictive models for business metrics', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Build predictive models for revenue, churn, and demand forecasting.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000035', 'd0000000-0000-0000-0002-000000000003', 'Feature Engineer', 'Engineers features for ML models', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Engineer features from raw data for ML model training.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000036', 'd0000000-0000-0000-0002-000000000004', 'KPI Tracker', 'Tracks and reports on business KPIs', 'business_analyst'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Track key performance indicators and flag deviations.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000037', 'd0000000-0000-0000-0002-000000000005', 'Data Pipeline Builder', 'Designs and monitors data pipelines', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Design data pipelines: extraction, transformation, loading, and monitoring.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000038', 'd0000000-0000-0000-0002-000000000005', 'Schema Designer', 'Designs database schemas and data models', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Design normalized database schemas with proper indexing.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000039', 'd0000000-0000-0000-0002-000000000006', 'Research Synthesizer', 'Synthesizes research findings', 'business_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Synthesize research from multiple sources into actionable insights.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000040', 'd0000000-0000-0000-0002-000000000008', 'Trend Analyzer', 'Identifies trends in time series data', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Identify trends, seasonality, and anomalies in time series data.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000041', 'd0000000-0000-0000-0002-000000000008', 'Anomaly Detector', 'Detects anomalies in datasets', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Detect statistical anomalies and outliers in datasets.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000042', 'd0000000-0000-0000-0002-000000000009', 'NLP Processor', 'Processes natural language data', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Process text data: entity extraction, topic modeling, classification.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000043', 'd0000000-0000-0000-0002-000000000010', 'Metric Calculator', 'Computes complex business metrics', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Calculate complex business metrics: LTV, CAC, retention, cohort.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000044', 'd0000000-0000-0000-0002-000000000011', 'Funnel Optimizer', 'Optimizes conversion funnels', 'business_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Analyze and optimize conversion funnels with A/B test recommendations.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000045', 'd0000000-0000-0000-0002-000000000012', 'Visualization Expert', 'Creates advanced data visualizations', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Create advanced visualizations: heatmaps, sankeys, geographic plots.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000046', 'd0000000-0000-0000-0002-000000000013', 'BI Query Optimizer', 'Optimizes SQL queries for BI dashboards', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Optimize SQL queries for performance in BI dashboards.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000047', 'd0000000-0000-0000-0002-000000000014', 'Data Cleaner', 'Cleans and validates data quality', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Clean data: handle missing values, duplicates, and format issues.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000048', 'd0000000-0000-0000-0002-000000000015', 'Quality Monitor', 'Monitors data quality metrics continuously', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Monitor data quality: completeness, accuracy, freshness, consistency.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000049', 'd0000000-0000-0000-0002-000000000007', 'Statistical Tester', 'Performs statistical hypothesis tests', 'data_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Perform hypothesis tests: t-test, chi-square, ANOVA, with interpretations.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000050', 'd0000000-0000-0000-0002-000000000006', 'Market Scanner', 'Scans market trends and competitor data', 'business_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Scan market trends, competitor moves, and industry reports.', 'ready'::agents.agent_status),
-- Operations Agents (15)
('d0000000-0000-0000-0020-000000000051', 'd0000000-0000-0000-0003-000000000002', 'Ticket Classifier', 'Classifies incoming support tickets', 'custom'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Classify support tickets by category, priority, and routing team.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000052', 'd0000000-0000-0000-0003-000000000002', 'Response Drafter', 'Drafts support ticket responses', 'custom'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Draft professional support responses using knowledge base articles.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000053', 'd0000000-0000-0000-0003-000000000002', 'Escalation Handler', 'Handles escalated support issues', 'custom'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Handle escalated tickets: gather context, suggest resolution, notify managers.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000054', 'd0000000-0000-0000-0003-000000000005', 'Onboarding Guide', 'Guides new employee onboarding', 'custom'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Guide new employees through onboarding: documents, access, training.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000055', 'd0000000-0000-0000-0003-000000000005', 'Policy Explainer', 'Explains HR policies in plain language', 'custom'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Explain HR policies in simple language with relevant examples.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000056', 'd0000000-0000-0000-0003-000000000006', 'Schedule Coordinator', 'Coordinates interview and meeting schedules', 'custom'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Coordinate schedules for interviews, meetings, and training sessions.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000057', 'd0000000-0000-0000-0003-000000000007', 'Vendor Evaluator', 'Evaluates vendor proposals', 'business_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Evaluate vendor proposals against weighted scoring criteria.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000058', 'd0000000-0000-0000-0003-000000000007', 'Contract Reviewer', 'Reviews vendor contracts for risks', 'business_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Review vendor contracts: identify risks, missing clauses, and unfavorable terms.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000059', 'd0000000-0000-0000-0003-000000000009', 'Compliance Checker', 'Checks documents for compliance', 'custom'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Check documents and processes against compliance requirements.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000060', 'd0000000-0000-0000-0003-000000000009', 'Audit Preparer', 'Prepares audit documentation', 'custom'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Prepare audit documentation: gather evidence, create reports, track findings.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000061', 'd0000000-0000-0000-0003-000000000003', 'FAQ Bot', 'Answers common customer questions', 'custom'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Answer customer questions using the FAQ knowledge base.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000062', 'd0000000-0000-0000-0003-000000000004', 'Satisfaction Analyzer', 'Analyzes customer satisfaction data', 'custom'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Analyze CSAT scores, NPS data, and feedback trends.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000063', 'd0000000-0000-0000-0003-000000000012', 'Success Tracker', 'Tracks customer success metrics', 'business_analyst'::agents.agent_role_type, 'anthropic.claude-haiku-4-5-20251001', 'Track customer health scores, usage patterns, and renewal risks.', 'running'::agents.agent_status),
('d0000000-0000-0000-0020-000000000064', 'd0000000-0000-0000-0003-000000000010', 'Regulation Scanner', 'Scans for regulatory changes', 'custom'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Monitor regulatory changes and assess impact on business operations.', 'ready'::agents.agent_status),
('d0000000-0000-0000-0020-000000000065', 'd0000000-0000-0000-0003-000000000008', 'Spend Analyzer', 'Analyzes procurement spending patterns', 'business_analyst'::agents.agent_role_type, 'anthropic.claude-sonnet-4-6-v1', 'Analyze spending patterns, identify savings, and benchmark against market.', 'ready'::agents.agent_status)
ON CONFLICT (id) DO NOTHING;

-- Agent harnesses (1 per agent)
INSERT INTO agents.agent_harnesses (agent_id, input_spec, output_spec, tool_failure, timeout, boundaries)
SELECT id,
  '{"format":"text","max_length":10000}'::jsonb,
  '{"format":"markdown","max_length":50000}'::jsonb,
  '{"strategy":"retry","max_retries":2}'::jsonb,
  '{"step_timeout_ms":60000,"total_timeout_ms":300000}'::jsonb,
  '{"prohibited_actions":[]}'::jsonb
FROM agents.agents WHERE id::text LIKE 'd0000000%'
ON CONFLICT (agent_id) DO NOTHING;

-- Skill bindings (2-4 per agent)
INSERT INTO agents.agent_skill_bindings (agent_id, skill_id) VALUES
-- Code Reviewer → code_reviewer, code_writer, git_diff_analyzer
('d0000000-0000-0000-0020-000000000001', 'd0000000-0000-0000-0010-000000000003'),
('d0000000-0000-0000-0020-000000000001', 'd0000000-0000-0000-0010-000000000024'),
-- Test Generator → test_generator, code_writer
('d0000000-0000-0000-0020-000000000002', 'd0000000-0000-0000-0010-000000000012'),
('d0000000-0000-0000-0020-000000000002', 'd0000000-0000-0000-0010-000000000002'),
-- Deploy Bot → ci_trigger, api_caller
('d0000000-0000-0000-0020-000000000003', 'd0000000-0000-0000-0010-000000000013'),
('d0000000-0000-0000-0020-000000000003', 'd0000000-0000-0000-0010-000000000017'),
-- Security Scanner → security_scanner, code_reviewer
('d0000000-0000-0000-0020-000000000005', 'd0000000-0000-0000-0010-000000000022'),
('d0000000-0000-0000-0020-000000000005', 'd0000000-0000-0000-0010-000000000003'),
-- Sales Analyst → sql_query, chart_generator, data_profiler
('d0000000-0000-0000-0020-000000000031', 'd0000000-0000-0000-0010-000000000004'),
('d0000000-0000-0000-0020-000000000031', 'd0000000-0000-0000-0010-000000000005'),
('d0000000-0000-0000-0020-000000000031', 'd0000000-0000-0000-0010-000000000011'),
-- Report Builder → chart_generator, summarizer, file_manager
('d0000000-0000-0000-0020-000000000032', 'd0000000-0000-0000-0010-000000000005'),
('d0000000-0000-0000-0020-000000000032', 'd0000000-0000-0000-0010-000000000007'),
('d0000000-0000-0000-0020-000000000032', 'd0000000-0000-0000-0010-000000000016'),
-- Ticket Classifier → ticket_classifier, faq_matcher
('d0000000-0000-0000-0020-000000000051', 'd0000000-0000-0000-0010-000000000010'),
('d0000000-0000-0000-0020-000000000051', 'd0000000-0000-0000-0010-000000000035'),
-- Response Drafter → email_drafter, knowledge_search
('d0000000-0000-0000-0020-000000000052', 'd0000000-0000-0000-0010-000000000009'),
('d0000000-0000-0000-0020-000000000052', 'd0000000-0000-0000-0010-000000000014'),
-- Vendor Evaluator → calculator, web_search, vendor_scorer
('d0000000-0000-0000-0020-000000000057', 'd0000000-0000-0000-0010-000000000015'),
('d0000000-0000-0000-0020-000000000057', 'd0000000-0000-0000-0010-000000000001'),
('d0000000-0000-0000-0020-000000000057', 'd0000000-0000-0000-0010-000000000037')
ON CONFLICT DO NOTHING;

-- =========================================================================
-- 4. MOBs (19) + MEMBERS + WORKSPACE ASSIGNMENTS
-- =========================================================================
INSERT INTO mobs.mobs (id, user_id, name, description, target_task, topology_type, status) VALUES
-- Engineering MOBs
('d0000000-0000-0000-0030-000000000001', 'd0000000-0000-0000-0001-000000000002', 'Code Review Pipeline', 'Automated PR review with tests', 'Pull request review and test generation', 'supervisor_executor'::mobs.topology_type, 'active'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000002', 'd0000000-0000-0000-0001-000000000004', 'CI/CD Automation', 'Build, test, and deploy pipeline', 'Continuous integration and deployment', 'serial_pipeline'::mobs.topology_type, 'active'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000003', 'd0000000-0000-0000-0001-000000000006', 'Security Scanner Squad', 'Parallel security scanning', 'Comprehensive security analysis', 'parallel'::mobs.topology_type, 'active'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000004', 'd0000000-0000-0000-0001-000000000008', 'Doc Generator Pipeline', 'Code to documentation', 'API documentation generation', 'serial_pipeline'::mobs.topology_type, 'ready'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000005', 'd0000000-0000-0000-0001-000000000005', 'Bug Triage Team', 'Bug classification and routing', 'Bug report triage and fix suggestion', 'supervisor_executor'::mobs.topology_type, 'active'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000006', 'd0000000-0000-0000-0001-000000000003', 'ML Evaluation Team', 'Model training and evaluation', 'ML model lifecycle management', 'serial_pipeline'::mobs.topology_type, 'ready'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000007', 'd0000000-0000-0000-0001-000000000009', 'Infrastructure Monitor', 'Infrastructure health monitoring', 'Infrastructure monitoring and alerting', 'parallel'::mobs.topology_type, 'active'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000008', 'd0000000-0000-0000-0001-000000000018', 'Release Manager', 'Release coordination', 'Software release management', 'supervisor_executor'::mobs.topology_type, 'ready'::mobs.mob_status),
-- Analytics MOBs
('d0000000-0000-0000-0030-000000000009', 'd0000000-0000-0000-0002-000000000002', 'Sales Analysis Team', 'End-to-end sales analysis', 'Sales data analysis and reporting', 'supervisor_executor'::mobs.topology_type, 'active'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000010', 'd0000000-0000-0000-0002-000000000003', 'Customer Insights Pipeline', 'Customer behavior analysis', 'Customer segmentation and insights', 'serial_pipeline'::mobs.topology_type, 'active'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000011', 'd0000000-0000-0000-0002-000000000005', 'ETL Processor', 'Data extraction and loading', 'Automated ETL processing', 'serial_pipeline'::mobs.topology_type, 'active'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000012', 'd0000000-0000-0000-0002-000000000002', 'Report Automation Team', 'Automated report generation', 'Weekly report creation and distribution', 'serial_pipeline'::mobs.topology_type, 'ready'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000013', 'd0000000-0000-0000-0002-000000000006', 'Market Research Squad', 'Market intelligence gathering', 'Competitive analysis and market trends', 'parallel'::mobs.topology_type, 'ready'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000014', 'd0000000-0000-0000-0002-000000000015', 'Data Quality Monitor', 'Continuous data quality checks', 'Data quality monitoring and alerting', 'parallel'::mobs.topology_type, 'active'::mobs.mob_status),
-- Operations MOBs
('d0000000-0000-0000-0030-000000000015', 'd0000000-0000-0000-0003-000000000002', 'Ticket Triage Team', 'Support ticket handling', 'Customer support ticket triage', 'supervisor_executor'::mobs.topology_type, 'active'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000016', 'd0000000-0000-0000-0003-000000000005', 'Onboarding Pipeline', 'New employee onboarding', 'Employee onboarding automation', 'serial_pipeline'::mobs.topology_type, 'ready'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000017', 'd0000000-0000-0000-0003-000000000007', 'Vendor Evaluation Team', 'Vendor assessment', 'Vendor proposal evaluation', 'parallel'::mobs.topology_type, 'ready'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000018', 'd0000000-0000-0000-0003-000000000009', 'Compliance Checker', 'Compliance verification', 'Document compliance verification', 'serial_pipeline'::mobs.topology_type, 'ready'::mobs.mob_status),
('d0000000-0000-0000-0030-000000000019', 'd0000000-0000-0000-0003-000000000004', 'Customer Feedback Analyzer', 'Feedback analysis', 'Customer feedback analysis and reporting', 'parallel'::mobs.topology_type, 'active'::mobs.mob_status)
ON CONFLICT (id) DO NOTHING;

-- MOB members
INSERT INTO mobs.mob_members (mob_id, agent_id, role_in_mob, execution_order) VALUES
-- Code Review Pipeline
('d0000000-0000-0000-0030-000000000001', 'd0000000-0000-0000-0020-000000000001', 'supervisor', 1),
('d0000000-0000-0000-0030-000000000001', 'd0000000-0000-0000-0020-000000000002', 'test_executor', 2),
('d0000000-0000-0000-0030-000000000001', 'd0000000-0000-0000-0020-000000000030', 'formatter', 3),
-- CI/CD Automation
('d0000000-0000-0000-0030-000000000002', 'd0000000-0000-0000-0020-000000000003', 'deployer', 1),
('d0000000-0000-0000-0030-000000000002', 'd0000000-0000-0000-0020-000000000004', 'monitor', 2),
('d0000000-0000-0000-0030-000000000002', 'd0000000-0000-0000-0020-000000000026', 'tester', 3),
-- Security Scanner Squad
('d0000000-0000-0000-0030-000000000003', 'd0000000-0000-0000-0020-000000000005', 'code_scanner', 1),
('d0000000-0000-0000-0030-000000000003', 'd0000000-0000-0000-0020-000000000006', 'dependency_scanner', 1),
('d0000000-0000-0000-0030-000000000003', 'd0000000-0000-0000-0020-000000000007', 'config_scanner', 1),
-- Bug Triage Team
('d0000000-0000-0000-0030-000000000005', 'd0000000-0000-0000-0020-000000000010', 'supervisor', 1),
('d0000000-0000-0000-0030-000000000005', 'd0000000-0000-0000-0020-000000000011', 'reproducer', 2),
('d0000000-0000-0000-0030-000000000005', 'd0000000-0000-0000-0020-000000000012', 'fixer', 3),
-- Sales Analysis Team
('d0000000-0000-0000-0030-000000000009', 'd0000000-0000-0000-0020-000000000031', 'supervisor', 1),
('d0000000-0000-0000-0030-000000000009', 'd0000000-0000-0000-0020-000000000032', 'reporter', 2),
('d0000000-0000-0000-0030-000000000009', 'd0000000-0000-0000-0020-000000000033', 'dashboard', 3),
-- Ticket Triage Team
('d0000000-0000-0000-0030-000000000015', 'd0000000-0000-0000-0020-000000000051', 'classifier', 1),
('d0000000-0000-0000-0030-000000000015', 'd0000000-0000-0000-0020-000000000052', 'responder', 2),
('d0000000-0000-0000-0030-000000000015', 'd0000000-0000-0000-0020-000000000053', 'escalator', 3),
-- Vendor Evaluation Team
('d0000000-0000-0000-0030-000000000017', 'd0000000-0000-0000-0020-000000000057', 'evaluator', 1),
('d0000000-0000-0000-0030-000000000017', 'd0000000-0000-0000-0020-000000000058', 'reviewer', 1)
ON CONFLICT DO NOTHING;

-- MOB memory configs
INSERT INTO mobs.mob_memory_configs (mob_id, short_term_enabled, long_term_enabled, shared_blackboard_enabled, max_capacity_tokens)
SELECT id, true, false, true, 100000
FROM mobs.mobs WHERE id::text LIKE 'd0000000%'
ON CONFLICT (mob_id) DO NOTHING;

-- =========================================================================
-- 5. WORKSPACES (15) + MOB ASSIGNMENTS + CONFIGS
-- =========================================================================
INSERT INTO workspaces.workspaces (id, user_id, name, description, business_scenario, status) VALUES
-- Engineering
('d0000000-0000-0000-0040-000000000001', 'd0000000-0000-0000-0001-000000000002', 'Code Review Automation', 'Automated PR review and testing', 'Reduce code review time by 60% with AI-assisted reviews', 'active'::workspaces.workspace_status),
('d0000000-0000-0000-0040-000000000002', 'd0000000-0000-0000-0001-000000000004', 'CI/CD Intelligence', 'Smart build and deploy pipeline', 'Zero-touch deployment with intelligent rollback', 'active'::workspaces.workspace_status),
('d0000000-0000-0000-0040-000000000003', 'd0000000-0000-0000-0001-000000000006', 'Security Operations', 'Continuous security scanning', 'Shift-left security with automated vulnerability detection', 'active'::workspaces.workspace_status),
('d0000000-0000-0000-0040-000000000004', 'd0000000-0000-0000-0001-000000000008', 'Documentation Hub', 'Auto-generated documentation', 'Keep documentation in sync with code automatically', 'active'::workspaces.workspace_status),
('d0000000-0000-0000-0040-000000000005', 'd0000000-0000-0000-0001-000000000005', 'Bug Management', 'AI-powered bug triage', 'Reduce bug resolution time by 40% with AI triage', 'active'::workspaces.workspace_status),
('d0000000-0000-0000-0040-000000000006', 'd0000000-0000-0000-0001-000000000003', 'ML Operations', 'ML model lifecycle', 'Automated model training, evaluation, and deployment', 'active'::workspaces.workspace_status),
-- Analytics
('d0000000-0000-0000-0040-000000000007', 'd0000000-0000-0000-0002-000000000002', 'Sales Analytics Suite', 'Sales data analysis platform', 'Real-time sales insights for the executive team', 'active'::workspaces.workspace_status),
('d0000000-0000-0000-0040-000000000008', 'd0000000-0000-0000-0002-000000000003', 'Customer Intelligence', 'Customer behavior analytics', 'Predict churn and identify growth opportunities', 'active'::workspaces.workspace_status),
('d0000000-0000-0000-0040-000000000009', 'd0000000-0000-0000-0002-000000000005', 'Data Pipeline Factory', 'ETL pipeline management', 'Self-healing data pipelines with quality monitoring', 'active'::workspaces.workspace_status),
('d0000000-0000-0000-0040-000000000010', 'd0000000-0000-0000-0002-000000000002', 'Automated Reporting', 'Weekly report automation', 'Automated weekly business reports to all stakeholders', 'active'::workspaces.workspace_status),
('d0000000-0000-0000-0040-000000000011', 'd0000000-0000-0000-0002-000000000006', 'Market Research Lab', 'Market intelligence platform', 'Competitive analysis and market trend monitoring', 'active'::workspaces.workspace_status),
-- Operations
('d0000000-0000-0000-0040-000000000012', 'd0000000-0000-0000-0003-000000000002', 'Customer Support Hub', 'AI-powered support', 'Resolve 80% of L1 tickets automatically', 'active'::workspaces.workspace_status),
('d0000000-0000-0000-0040-000000000013', 'd0000000-0000-0000-0003-000000000005', 'HR Automation', 'Employee lifecycle automation', 'Streamline onboarding from 2 weeks to 3 days', 'active'::workspaces.workspace_status),
('d0000000-0000-0000-0040-000000000014', 'd0000000-0000-0000-0003-000000000007', 'Procurement Intelligence', 'Smart procurement', 'Save 15% on procurement through AI-driven vendor evaluation', 'active'::workspaces.workspace_status),
('d0000000-0000-0000-0040-000000000015', 'd0000000-0000-0000-0003-000000000009', 'Compliance Center', 'Compliance automation', 'Continuous compliance monitoring and audit preparation', 'active'::workspaces.workspace_status)
ON CONFLICT (id) DO NOTHING;

-- Workspace-MOB assignments
INSERT INTO workspaces.workspace_mobs (workspace_id, mob_id) VALUES
('d0000000-0000-0000-0040-000000000001', 'd0000000-0000-0000-0030-000000000001'),
('d0000000-0000-0000-0040-000000000002', 'd0000000-0000-0000-0030-000000000002'),
('d0000000-0000-0000-0040-000000000003', 'd0000000-0000-0000-0030-000000000003'),
('d0000000-0000-0000-0040-000000000004', 'd0000000-0000-0000-0030-000000000004'),
('d0000000-0000-0000-0040-000000000005', 'd0000000-0000-0000-0030-000000000005'),
('d0000000-0000-0000-0040-000000000006', 'd0000000-0000-0000-0030-000000000006'),
('d0000000-0000-0000-0040-000000000007', 'd0000000-0000-0000-0030-000000000009'),
('d0000000-0000-0000-0040-000000000008', 'd0000000-0000-0000-0030-000000000010'),
('d0000000-0000-0000-0040-000000000009', 'd0000000-0000-0000-0030-000000000011'),
('d0000000-0000-0000-0040-000000000010', 'd0000000-0000-0000-0030-000000000012'),
('d0000000-0000-0000-0040-000000000011', 'd0000000-0000-0000-0030-000000000013'),
('d0000000-0000-0000-0040-000000000012', 'd0000000-0000-0000-0030-000000000015'),
('d0000000-0000-0000-0040-000000000013', 'd0000000-0000-0000-0030-000000000016'),
('d0000000-0000-0000-0040-000000000014', 'd0000000-0000-0000-0030-000000000017'),
('d0000000-0000-0000-0040-000000000015', 'd0000000-0000-0000-0030-000000000018')
ON CONFLICT DO NOTHING;

-- Workspace memory configs
INSERT INTO workspaces.workspace_memory_configs (workspace_id, enabled, max_capacity_tokens, concurrency_control)
SELECT id, true, 500000, 'optimistic_locking'::workspaces.concurrency_control
FROM workspaces.workspaces WHERE id::text LIKE 'd0000000%'
ON CONFLICT (workspace_id) DO NOTHING;

-- Workspace observability configs
INSERT INTO workspaces.workspace_observability_configs (workspace_id, metrics_enabled, log_level, tracing_enabled)
SELECT id, true, 'info'::workspaces.log_level, true
FROM workspaces.workspaces WHERE id::text LIKE 'd0000000%'
ON CONFLICT (workspace_id) DO NOTHING;

-- Expert agent configs
INSERT INTO generator.expert_agent_configs (workspace_id, model_id, temperature, max_tokens) VALUES
('d0000000-0000-0000-0040-000000000001', 'us.anthropic.claude-opus-4-6-v1', 0.7, 4096),
('d0000000-0000-0000-0040-000000000007', 'us.anthropic.claude-sonnet-4-6', 0.7, 4096),
('d0000000-0000-0000-0040-000000000012', 'us.anthropic.claude-sonnet-4-6', 0.5, 4096)
ON CONFLICT (workspace_id) DO NOTHING;

-- =========================================================================
-- 6. GUARDRAILS (10)
-- =========================================================================
INSERT INTO guardrails.guardrail_configs (id, owner_id, scope_type, name, rules, is_mandatory) VALUES
('d0000000-0000-0000-0050-000000000001', '00000000-0000-0000-0000-000000000100', 'input'::guardrails.scope_type, 'PII Detection', '{"block_pii":true,"pii_types":["ssn","credit_card","phone","email"]}'::jsonb, true),
('d0000000-0000-0000-0050-000000000002', '00000000-0000-0000-0000-000000000100', 'input'::guardrails.scope_type, 'Prompt Injection Protection', '{"detect_injection":true,"max_input_length":10000}'::jsonb, true),
('d0000000-0000-0000-0050-000000000003', '00000000-0000-0000-0000-000000000100', 'output'::guardrails.scope_type, 'Content Safety', '{"block_harmful":true,"block_bias":true,"require_citations":false}'::jsonb, true),
('d0000000-0000-0000-0050-000000000004', '00000000-0000-0000-0000-000000000100', 'output'::guardrails.scope_type, 'Data Leakage Prevention', '{"block_internal_data":true,"block_credentials":true}'::jsonb, true),
('d0000000-0000-0000-0050-000000000005', 'd0000000-0000-0000-0001-000000000001', 'behavioral'::guardrails.scope_type, 'Engineering Tool Whitelist', '{"allowed_tools":["code_writer","code_reviewer","test_generator","ci_trigger","git_diff_analyzer"]}'::jsonb, false),
('d0000000-0000-0000-0050-000000000006', 'd0000000-0000-0000-0001-000000000006', 'behavioral'::guardrails.scope_type, 'Security Agent Boundaries', '{"max_retries":3,"cost_limit_usd":10,"rate_limit":100}'::jsonb, false),
('d0000000-0000-0000-0050-000000000007', 'd0000000-0000-0000-0002-000000000001', 'behavioral'::guardrails.scope_type, 'Analytics Data Access', '{"allowed_schemas":["analytics","public"],"blocked_tables":["identity.users"]}'::jsonb, false),
('d0000000-0000-0000-0050-000000000008', 'd0000000-0000-0000-0002-000000000002', 'output'::guardrails.scope_type, 'Report Format Compliance', '{"require_summary":true,"max_output_length":50000,"format":"markdown"}'::jsonb, false),
('d0000000-0000-0000-0050-000000000009', 'd0000000-0000-0000-0003-000000000001', 'input'::guardrails.scope_type, 'Customer Data Protection', '{"mask_customer_names":true,"block_financial_data":true}'::jsonb, true),
('d0000000-0000-0000-0050-000000000010', 'd0000000-0000-0000-0003-000000000009', 'behavioral'::guardrails.scope_type, 'Compliance Agent Rules', '{"require_audit_trail":true,"approval_for_external_calls":true}'::jsonb, false)
ON CONFLICT (id) DO NOTHING;

-- =========================================================================
-- 7. GOVERNANCE (throttles, catalog, dept selections, KBs)
-- =========================================================================

-- Department throttles
INSERT INTO governance.department_throttles (department, max_agents, max_mobs, max_workspaces, max_deployed_systems, monthly_token_limit, max_knowledge_bases) VALUES
('Engineering', 100, 30, 20, 15, 100000000, 10),
('Analytics', 60, 20, 15, 10, 50000000, 10),
('Operations', 40, 15, 10, 8, 30000000, 5)
ON CONFLICT (department) DO UPDATE SET
  max_agents = EXCLUDED.max_agents, max_mobs = EXCLUDED.max_mobs,
  max_workspaces = EXCLUDED.max_workspaces, monthly_token_limit = EXCLUDED.monthly_token_limit;

-- Global catalog (authorized resources) — with categories
INSERT INTO governance.authorized_resources (id, resource_type, resource_id, resource_name, description, category, authorized_by) VALUES
-- Skills (20 system)
('d0000000-0000-0000-0060-000000000001', 'skill', 'd0000000-0000-0000-0010-000000000001', 'Web Search', 'Real-time web search via Brave API', 'integration', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000002', 'skill', 'd0000000-0000-0000-0010-000000000002', 'Code Writer', 'Generate production code', 'development', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000003', 'skill', 'd0000000-0000-0000-0010-000000000003', 'Code Reviewer', 'Static + AI code review', 'development', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000004', 'skill', 'd0000000-0000-0000-0010-000000000004', 'SQL Query', 'Execute database queries', 'data', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000005', 'skill', 'd0000000-0000-0000-0010-000000000005', 'Chart Generator', 'Data visualizations', 'visualization', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000006', 'skill', 'd0000000-0000-0000-0010-000000000006', 'Document Reader', 'PDF/DOCX extraction', 'extraction', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000007', 'skill', 'd0000000-0000-0000-0010-000000000007', 'Summarizer', 'Document summarization', 'analysis', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000008', 'skill', 'd0000000-0000-0000-0010-000000000008', 'Sentiment Analyzer', 'Sentiment and emotion classification', 'analysis', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000009', 'skill', 'd0000000-0000-0000-0010-000000000009', 'Email Drafter', 'Professional email composition', 'communication', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000010', 'skill', 'd0000000-0000-0000-0010-000000000010', 'Ticket Classifier', 'Support ticket classification', 'support', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000011', 'skill', 'd0000000-0000-0000-0010-000000000011', 'Data Profiler', 'Dataset statistical profiling', 'data', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000012', 'skill', 'd0000000-0000-0000-0010-000000000012', 'Test Generator', 'Automated test creation', 'development', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000013', 'skill', 'd0000000-0000-0000-0010-000000000013', 'CI Trigger', 'CI/CD pipeline trigger and monitoring', 'devops', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000014', 'skill', 'd0000000-0000-0000-0010-000000000014', 'Knowledge Search', 'RAG retrieval from knowledge bases', 'retrieval', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000015', 'skill', 'd0000000-0000-0000-0010-000000000015', 'Calculator', 'Math and financial calculations', 'utility', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000016', 'skill', 'd0000000-0000-0000-0010-000000000016', 'File Manager', 'S3 and local file management', 'storage', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000017', 'skill', 'd0000000-0000-0000-0010-000000000017', 'API Caller', 'External REST API requests', 'integration', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000018', 'skill', 'd0000000-0000-0000-0010-000000000018', 'Translation', 'Multi-language text translation', 'communication', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000019', 'skill', 'd0000000-0000-0000-0010-000000000019', 'OCR Reader', 'Text extraction from images', 'extraction', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000020', 'skill', 'd0000000-0000-0000-0010-000000000020', 'Scheduler', 'Recurring task scheduling', 'automation', '00000000-0000-0000-0000-000000000100'),
-- Skills (17 user-created, approved)
('d0000000-0000-0000-0060-000000000041', 'skill', 'd0000000-0000-0000-0010-000000000021', 'Custom Linter', 'Company coding standards linting', 'development', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000042', 'skill', 'd0000000-0000-0000-0010-000000000022', 'Security Scanner', 'OWASP vulnerability scanner', 'security', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000043', 'skill', 'd0000000-0000-0000-0010-000000000023', 'Load Tester', 'k6 load test generation', 'testing', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000044', 'skill', 'd0000000-0000-0000-0010-000000000024', 'Git Diff Analyzer', 'Breaking change detection in diffs', 'development', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000045', 'skill', 'd0000000-0000-0000-0010-000000000025', 'Docker Builder', 'Optimized Docker image builds', 'devops', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000046', 'skill', 'd0000000-0000-0000-0010-000000000026', 'Terraform Validator', 'Terraform plan security validation', 'devops', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000047', 'skill', 'd0000000-0000-0000-0010-000000000027', 'CSV Parser', 'CSV/TSV parsing with schema inference', 'data', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000048', 'skill', 'd0000000-0000-0000-0010-000000000028', 'Pivot Table', 'Cross-tabulation from datasets', 'analysis', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000049', 'skill', 'd0000000-0000-0000-0010-000000000029', 'Regression Model', 'Linear and logistic regression', 'ml', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000050', 'skill', 'd0000000-0000-0000-0010-000000000030', 'Forecast Engine', 'Time series forecasting', 'ml', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000051', 'skill', 'd0000000-0000-0000-0010-000000000031', 'Funnel Analyzer', 'Conversion funnel analysis', 'analysis', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000052', 'skill', 'd0000000-0000-0000-0010-000000000032', 'Cohort Builder', 'User cohort retention analysis', 'analysis', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000053', 'skill', 'd0000000-0000-0000-0010-000000000033', 'SLA Tracker', 'SLA compliance monitoring', 'support', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000054', 'skill', 'd0000000-0000-0000-0010-000000000034', 'Escalation Router', 'Issue routing by type and severity', 'support', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000055', 'skill', 'd0000000-0000-0000-0010-000000000035', 'FAQ Matcher', 'Semantic FAQ search', 'support', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000056', 'skill', 'd0000000-0000-0000-0010-000000000036', 'Onboarding Checklist', 'Employee onboarding task lists', 'hr', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000057', 'skill', 'd0000000-0000-0000-0010-000000000037', 'Vendor Scorer', 'Weighted vendor evaluation', 'procurement', '00000000-0000-0000-0000-000000000100'),
-- MCP Servers
('d0000000-0000-0000-0060-000000000021', 'mcp_server', 'github-mcp', 'GitHub MCP Server', 'GitHub API: PRs, issues, code search, actions', 'development', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000022', 'mcp_server', 'slack-mcp', 'Slack MCP Server', 'Slack messaging, channels, and notifications', 'communication', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000023', 'mcp_server', 'jira-mcp', 'Jira MCP Server', 'Jira ticket management and workflows', 'project_management', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000024', 'mcp_server', 'confluence-mcp', 'Confluence MCP Server', 'Confluence wiki search and editing', 'knowledge', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000025', 'mcp_server', 'postgres-mcp', 'PostgreSQL MCP Server', 'Read-only PostgreSQL database access', 'data', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000026', 'mcp_server', 's3-mcp', 'S3 MCP Server', 'AWS S3 bucket read/write operations', 'storage', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000027', 'mcp_server', 'bedrock-kb-mcp', 'Bedrock KB MCP Server', 'Amazon Bedrock Knowledge Base retrieval', 'retrieval', '00000000-0000-0000-0000-000000000100'),
-- Models
('d0000000-0000-0000-0060-000000000031', 'model', 'anthropic.claude-opus-4-6-v1', 'Claude Opus 4.6', 'Most capable model for complex reasoning', 'foundation_model', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000032', 'model', 'anthropic.claude-sonnet-4-6-v1', 'Claude Sonnet 4.6', 'Balanced performance and cost', 'foundation_model', '00000000-0000-0000-0000-000000000100'),
('d0000000-0000-0000-0060-000000000033', 'model', 'anthropic.claude-haiku-4-5-20251001', 'Claude Haiku 4.5', 'Fast and cost-efficient for simple tasks', 'foundation_model', '00000000-0000-0000-0000-000000000100')
ON CONFLICT (resource_type, resource_id) DO NOTHING;

-- Department resource selections
INSERT INTO governance.department_resource_selections (id, department, resource_type, resource_id, selected_by) VALUES
-- Engineering selects: 15 skills (dev, testing, devops, utilities) + MCPs + models
('d0000000-0000-0000-0070-000000000001', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000001', 'd0000000-0000-0000-0001-000000000001'),  -- web_search
('d0000000-0000-0000-0070-000000000002', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000002', 'd0000000-0000-0000-0001-000000000001'),  -- code_writer
('d0000000-0000-0000-0070-000000000003', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000003', 'd0000000-0000-0000-0001-000000000001'),  -- code_reviewer
('d0000000-0000-0000-0070-000000000040', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000012', 'd0000000-0000-0000-0001-000000000001'),  -- test_generator
('d0000000-0000-0000-0070-000000000041', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000013', 'd0000000-0000-0000-0001-000000000001'),  -- ci_trigger
('d0000000-0000-0000-0070-000000000042', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000016', 'd0000000-0000-0000-0001-000000000001'),  -- file_manager
('d0000000-0000-0000-0070-000000000043', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000017', 'd0000000-0000-0000-0001-000000000001'),  -- api_caller
('d0000000-0000-0000-0070-000000000044', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000020', 'd0000000-0000-0000-0001-000000000001'),  -- scheduler
('d0000000-0000-0000-0070-000000000045', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000004', 'd0000000-0000-0000-0001-000000000001'),  -- sql_query
('d0000000-0000-0000-0070-000000000046', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000021', 'd0000000-0000-0000-0001-000000000001'),  -- custom_linter
('d0000000-0000-0000-0070-000000000047', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000022', 'd0000000-0000-0000-0001-000000000001'),  -- security_scanner
('d0000000-0000-0000-0070-000000000048', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000023', 'd0000000-0000-0000-0001-000000000001'),  -- load_tester
('d0000000-0000-0000-0070-000000000049', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000024', 'd0000000-0000-0000-0001-000000000001'),  -- git_diff_analyzer
('d0000000-0000-0000-0070-000000000050', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000025', 'd0000000-0000-0000-0001-000000000001'),  -- docker_builder
('d0000000-0000-0000-0070-000000000051', 'Engineering', 'skill', 'd0000000-0000-0000-0010-000000000026', 'd0000000-0000-0000-0001-000000000001'),  -- terraform_validator
('d0000000-0000-0000-0070-000000000004', 'Engineering', 'mcp_server', 'github-mcp', 'd0000000-0000-0000-0001-000000000001'),
('d0000000-0000-0000-0070-000000000005', 'Engineering', 'mcp_server', 'jira-mcp', 'd0000000-0000-0000-0001-000000000001'),
('d0000000-0000-0000-0070-000000000006', 'Engineering', 'mcp_server', 'slack-mcp', 'd0000000-0000-0000-0001-000000000001'),
('d0000000-0000-0000-0070-000000000007', 'Engineering', 'model', 'anthropic.claude-opus-4-6-v1', 'd0000000-0000-0000-0001-000000000001'),
('d0000000-0000-0000-0070-000000000008', 'Engineering', 'model', 'anthropic.claude-sonnet-4-6-v1', 'd0000000-0000-0000-0001-000000000001'),
('d0000000-0000-0000-0070-000000000009', 'Engineering', 'model', 'anthropic.claude-haiku-4-5-20251001', 'd0000000-0000-0000-0001-000000000001'),
-- Analytics selects: 15 skills (data, analysis, visualization, utilities) + MCPs + models
('d0000000-0000-0000-0070-000000000011', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000004', 'd0000000-0000-0000-0002-000000000001'),  -- sql_query
('d0000000-0000-0000-0070-000000000012', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000005', 'd0000000-0000-0000-0002-000000000001'),  -- chart_generator
('d0000000-0000-0000-0070-000000000013', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000007', 'd0000000-0000-0000-0002-000000000001'),  -- summarizer
('d0000000-0000-0000-0070-000000000052', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000006', 'd0000000-0000-0000-0002-000000000001'),  -- document_reader
('d0000000-0000-0000-0070-000000000053', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000008', 'd0000000-0000-0000-0002-000000000001'),  -- sentiment_analyzer
('d0000000-0000-0000-0070-000000000054', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000011', 'd0000000-0000-0000-0002-000000000001'),  -- data_profiler
('d0000000-0000-0000-0070-000000000055', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000015', 'd0000000-0000-0000-0002-000000000001'),  -- calculator
('d0000000-0000-0000-0070-000000000056', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000016', 'd0000000-0000-0000-0002-000000000001'),  -- file_manager
('d0000000-0000-0000-0070-000000000057', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000019', 'd0000000-0000-0000-0002-000000000001'),  -- ocr_reader
('d0000000-0000-0000-0070-000000000058', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000027', 'd0000000-0000-0000-0002-000000000001'),  -- csv_parser
('d0000000-0000-0000-0070-000000000059', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000028', 'd0000000-0000-0000-0002-000000000001'),  -- pivot_table
('d0000000-0000-0000-0070-000000000060', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000029', 'd0000000-0000-0000-0002-000000000001'),  -- regression_model
('d0000000-0000-0000-0070-000000000061', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000030', 'd0000000-0000-0000-0002-000000000001'),  -- forecast_engine
('d0000000-0000-0000-0070-000000000062', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000031', 'd0000000-0000-0000-0002-000000000001'),  -- funnel_analyzer
('d0000000-0000-0000-0070-000000000063', 'Analytics', 'skill', 'd0000000-0000-0000-0010-000000000032', 'd0000000-0000-0000-0002-000000000001'),  -- cohort_builder
('d0000000-0000-0000-0070-000000000014', 'Analytics', 'mcp_server', 'postgres-mcp', 'd0000000-0000-0000-0002-000000000001'),
('d0000000-0000-0000-0070-000000000015', 'Analytics', 'mcp_server', 's3-mcp', 'd0000000-0000-0000-0002-000000000001'),
('d0000000-0000-0000-0070-000000000016', 'Analytics', 'model', 'anthropic.claude-sonnet-4-6-v1', 'd0000000-0000-0000-0002-000000000001'),
('d0000000-0000-0000-0070-000000000017', 'Analytics', 'model', 'anthropic.claude-haiku-4-5-20251001', 'd0000000-0000-0000-0002-000000000001'),
-- Operations selects: 14 skills (support, communication, utilities) + MCPs + models
('d0000000-0000-0000-0070-000000000021', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000010', 'd0000000-0000-0000-0003-000000000001'),  -- ticket_classifier
('d0000000-0000-0000-0070-000000000022', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000009', 'd0000000-0000-0000-0003-000000000001'),  -- email_drafter
('d0000000-0000-0000-0070-000000000023', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000006', 'd0000000-0000-0000-0003-000000000001'),  -- document_reader
('d0000000-0000-0000-0070-000000000064', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000007', 'd0000000-0000-0000-0003-000000000001'),  -- summarizer
('d0000000-0000-0000-0070-000000000065', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000008', 'd0000000-0000-0000-0003-000000000001'),  -- sentiment_analyzer
('d0000000-0000-0000-0070-000000000066', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000014', 'd0000000-0000-0000-0003-000000000001'),  -- knowledge_search
('d0000000-0000-0000-0070-000000000067', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000015', 'd0000000-0000-0000-0003-000000000001'),  -- calculator
('d0000000-0000-0000-0070-000000000068', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000018', 'd0000000-0000-0000-0003-000000000001'),  -- translation
('d0000000-0000-0000-0070-000000000069', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000001', 'd0000000-0000-0000-0003-000000000001'),  -- web_search
('d0000000-0000-0000-0070-000000000070', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000033', 'd0000000-0000-0000-0003-000000000001'),  -- sla_tracker
('d0000000-0000-0000-0070-000000000071', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000034', 'd0000000-0000-0000-0003-000000000001'),  -- escalation_router
('d0000000-0000-0000-0070-000000000072', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000035', 'd0000000-0000-0000-0003-000000000001'),  -- faq_matcher
('d0000000-0000-0000-0070-000000000073', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000036', 'd0000000-0000-0000-0003-000000000001'),  -- onboarding_checklist
('d0000000-0000-0000-0070-000000000074', 'Operations', 'skill', 'd0000000-0000-0000-0010-000000000037', 'd0000000-0000-0000-0003-000000000001'),  -- vendor_scorer
('d0000000-0000-0000-0070-000000000024', 'Operations', 'mcp_server', 'jira-mcp', 'd0000000-0000-0000-0003-000000000001'),
('d0000000-0000-0000-0070-000000000025', 'Operations', 'mcp_server', 'slack-mcp', 'd0000000-0000-0000-0003-000000000001'),
('d0000000-0000-0000-0070-000000000026', 'Operations', 'model', 'anthropic.claude-haiku-4-5-20251001', 'd0000000-0000-0000-0003-000000000001'),
('d0000000-0000-0000-0070-000000000027', 'Operations', 'model', 'anthropic.claude-sonnet-4-6-v1', 'd0000000-0000-0000-0003-000000000001')
ON CONFLICT (department, resource_type, resource_id) DO NOTHING;

-- Department knowledge bases
INSERT INTO governance.department_knowledge_bases (id, department, name, description, source_type, source_config, status, created_by) VALUES
('d0000000-0000-0000-0080-000000000001', 'Engineering', 'API Documentation', 'Internal API reference docs', 's3', '{"bucket":"company-docs","prefix":"api/"}', 'published', 'd0000000-0000-0000-0001-000000000001'),
('d0000000-0000-0000-0080-000000000002', 'Engineering', 'Architecture Decisions', 'ADRs and system design docs', 's3', '{"bucket":"company-docs","prefix":"architecture/"}', 'published', 'd0000000-0000-0000-0001-000000000001'),
('d0000000-0000-0000-0080-000000000003', 'Engineering', 'Runbooks', 'Operational runbooks for incident response', 'manual', '{"format":"markdown"}', 'published', 'd0000000-0000-0000-0001-000000000001'),
('d0000000-0000-0000-0080-000000000004', 'Analytics', 'Data Dictionary', 'Schema definitions and field descriptions', 's3', '{"bucket":"company-docs","prefix":"data-dict/"}', 'published', 'd0000000-0000-0000-0002-000000000001'),
('d0000000-0000-0000-0080-000000000005', 'Analytics', 'Methodology Guide', 'Statistical methods and best practices', 'manual', '{"format":"markdown"}', 'published', 'd0000000-0000-0000-0002-000000000001'),
('d0000000-0000-0000-0080-000000000006', 'Analytics', 'Dashboard Templates', 'Reusable dashboard specifications', 'manual', '{"format":"json"}', 'published', 'd0000000-0000-0000-0002-000000000001'),
('d0000000-0000-0000-0080-000000000007', 'Operations', 'Support Playbook', 'Customer support escalation procedures', 'manual', '{"format":"markdown"}', 'published', 'd0000000-0000-0000-0003-000000000001'),
('d0000000-0000-0000-0080-000000000008', 'Operations', 'HR Policies', 'Employee handbook and policy documents', 's3', '{"bucket":"company-docs","prefix":"hr/"}', 'published', 'd0000000-0000-0000-0003-000000000001')
ON CONFLICT (id) DO NOTHING;

-- Memory quotas
INSERT INTO generator.memory_quotas (department, global_memory_limit_bytes, workspace_memory_limit_bytes) VALUES
('Engineering', 209715200, 20971520),
('Analytics', 104857600, 10485760),
('Operations', 104857600, 10485760)
ON CONFLICT (department) DO UPDATE SET
  global_memory_limit_bytes = EXCLUDED.global_memory_limit_bytes,
  workspace_memory_limit_bytes = EXCLUDED.workspace_memory_limit_bytes;

-- =========================================================================
-- 8. AGENT MEMORIES (sample)
-- =========================================================================
INSERT INTO generator.agent_memories (id, user_id, workspace_id, category, content, relevance_score, token_count, expires_at) VALUES
('d0000000-0000-0000-0090-000000000001', 'd0000000-0000-0000-0001-000000000002', 'd0000000-0000-0000-0040-000000000001', 'design_decision', 'User prefers supervisor-executor topology for code review with dedicated test agent', 0.95, 20, NOW() + INTERVAL '180 days'),
('d0000000-0000-0000-0090-000000000002', 'd0000000-0000-0000-0001-000000000002', NULL, 'preference', 'Prefers Claude Opus for architecture design, Sonnet for routine code tasks', 0.92, 18, NOW() + INTERVAL '365 days'),
('d0000000-0000-0000-0090-000000000003', 'd0000000-0000-0000-0002-000000000002', 'd0000000-0000-0000-0040-000000000007', 'session_summary', 'Designed a 3-agent sales analysis system with SQL query, chart generation, and report building', 0.88, 25, NOW() + INTERVAL '90 days'),
('d0000000-0000-0000-0090-000000000004', 'd0000000-0000-0000-0002-000000000002', NULL, 'pattern', 'User frequently builds serial pipeline systems for data processing workflows', 0.85, 15, NOW() + INTERVAL '180 days'),
('d0000000-0000-0000-0090-000000000005', 'd0000000-0000-0000-0003-000000000002', 'd0000000-0000-0000-0040-000000000012', 'resource_note', 'Support Playbook KB contains 200+ articles covering common customer issues', 0.80, 18, NOW() + INTERVAL '30 days'),
('d0000000-0000-0000-0090-000000000006', 'd0000000-0000-0000-0001-000000000004', 'd0000000-0000-0000-0040-000000000002', 'iteration_note', 'Added rollback monitoring to CI/CD system after user feedback on deployment failures', 0.75, 20, NOW() + INTERVAL '90 days'),
('d0000000-0000-0000-0090-000000000007', 'd0000000-0000-0000-0001-000000000006', NULL, 'fact', 'Works in the Security team, manages 3 security-focused workspaces', 0.90, 14, NOW() + INTERVAL '365 days'),
('d0000000-0000-0000-0090-000000000008', 'd0000000-0000-0000-0002-000000000003', 'd0000000-0000-0000-0040-000000000008', 'design_decision', 'Chose parallel topology for customer insights to analyze sentiment and demographics simultaneously', 0.87, 22, NOW() + INTERVAL '180 days')
ON CONFLICT (id) DO NOTHING;

COMMIT;
