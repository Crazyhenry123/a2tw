# =============================================================================
# Agent2TheWorld — Developer Commands
# =============================================================================

.PHONY: help up down restart logs build health clean infra-up infra-down \
        db-shell redis-shell deploy-dev

COMPOSE = docker compose

help: ## Show this help
	@grep -E '^[a-zA-Z_%-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------------------
# Docker Compose (for CI or Docker-equipped machines)
# ---------------------------------------------------------------------------

up: ## Start all services (docker compose up -d --build)
	@test -f .env || cp .env.example .env
	$(COMPOSE) up -d --build

down: ## Stop all services
	$(COMPOSE) down

restart: ## Restart all services
	$(COMPOSE) restart

logs: ## Tail logs for all services
	$(COMPOSE) logs -f --tail=100

logs-%: ## Tail logs for a specific service (e.g., make logs-identity)
	$(COMPOSE) logs -f --tail=100 $*

build: ## Build all Docker images (no start)
	$(COMPOSE) build

health: ## Check health of all running services
	@bash scripts/check-health.sh

infra-up: ## Start only data stores (postgres, redis, dynamodb, localstack)
	$(COMPOSE) up -d postgres redis dynamodb-local localstack

infra-down: ## Stop data stores
	$(COMPOSE) stop postgres redis dynamodb-local localstack

clean: ## Remove all containers, images, and volumes
	$(COMPOSE) down -v --rmi all --remove-orphans

db-shell: ## Open psql shell in postgres
	$(COMPOSE) exec postgres psql -U dev -d agent2theworld

redis-shell: ## Open redis-cli in redis
	$(COMPOSE) exec redis redis-cli

# ---------------------------------------------------------------------------
# AWS CodeBuild (primary build path — no local Docker needed)
# ---------------------------------------------------------------------------

deploy-dev: ## Trigger CodeBuild to build images and deploy to ECS dev
	@echo "Triggering CodeBuild for dev environment..."
	aws codebuild start-build \
		--project-name a2tw-service-build \
		--environment-variables-override \
			"name=ENV_NAME,value=dev,type=PLAINTEXT" \
			"name=IMAGE_TAG,value=dev-$$(git rev-parse --short HEAD),type=PLAINTEXT" \
		--source-version $$(git rev-parse HEAD)
	@echo "Build started. Monitor at: https://console.aws.amazon.com/codesuite/codebuild/projects/a2tw-service-build/build-history"

deploy-staging: ## Trigger CodeBuild for staging
	@echo "Triggering CodeBuild for staging environment..."
	aws codebuild start-build \
		--project-name a2tw-service-build \
		--environment-variables-override \
			"name=ENV_NAME,value=staging,type=PLAINTEXT" \
			"name=IMAGE_TAG,value=staging-$$(git rev-parse --short HEAD),type=PLAINTEXT" \
		--source-version $$(git rev-parse HEAD)

build-status: ## Check latest CodeBuild build status
	@aws codebuild list-builds-for-project --project-name a2tw-service-build --max-items 1 \
		| python3 -c "import sys,json; bid=json.load(sys.stdin)['ids'][0]; print(bid)" \
		| xargs -I{} aws codebuild batch-get-builds --ids {} \
		| python3 -c "import sys,json; b=json.load(sys.stdin)['builds'][0]; print(f'Build: {b[\"id\"]}\nStatus: {b[\"buildStatus\"]}\nPhase: {b.get(\"currentPhase\",\"N/A\")}')"

# ---------------------------------------------------------------------------
# ECS Operations
# ---------------------------------------------------------------------------

ecs-status: ## Show status of all ECS services
	@aws ecs list-services --cluster a2tw-dev --output text | while read -r line; do \
		arn=$$(echo "$$line" | awk '{print $$NF}'); \
		name=$$(echo "$$arn" | rev | cut -d/ -f1 | rev); \
		status=$$(aws ecs describe-services --cluster a2tw-dev --services "$$arn" --query 'services[0].{running:runningCount,desired:desiredCount,status:status}' --output text 2>/dev/null); \
		echo "$$name: $$status"; \
	done

ecs-logs-%: ## Tail CloudWatch logs for a service (e.g., make ecs-logs-identity)
	aws logs tail /ecs/a2tw-dev/$* --follow --since 5m

# ---------------------------------------------------------------------------
# Local Development (run services on host without Docker)
# ---------------------------------------------------------------------------

install-local: ## Install all packages + services in editable mode for local dev
	pip install -e packages/a2tw_dal/ -e packages/a2tw_common/
	@for svc in identity credential core_domain system_generator deployment guardrail observability audit_governance; do \
		echo "Installing $$svc..."; \
		pip install -e services/$$svc/; \
	done

run-%: ## Run a single service locally (e.g., make run-identity)
	cd services/$* && A2TW_PG_HOST=localhost A2TW_REDIS_URL=redis://localhost:6379/0 \
		uvicorn app.main:app --host 0.0.0.0 --port $$(python -c "from app.config import settings; print(settings.service_port)") --reload
