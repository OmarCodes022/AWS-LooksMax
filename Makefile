REGION       = eu-west-3
TABLE        = looksmax-results
LOG_RECEIVER = /aws/lambda/rekognition-test-ReceiverFunction-0ZO9LfXWMgKx
LOG_UPLOAD   = /aws/lambda/participants-stack-UploadAndAnalyzeFunction-saol5bWT9JRe

.PHONY: build deploy clean participant-deploy logs-receiver logs-upload flush

# ── Host stack ────────────────────────────────────────────────────────────────

build:
	sam build

deploy: build
	sam deploy

clean:
	rm -rf .aws-sam/build .aws-sam/cache

# ── Participant stack ─────────────────────────────────────────────────────────

participant-deploy:
	cd participant_template && sam build && sam deploy

# ── Observability ─────────────────────────────────────────────────────────────

logs-receiver:
	aws logs tail $(LOG_RECEIVER) --region $(REGION) --follow

logs-upload:
	aws logs tail $(LOG_UPLOAD) --region $(REGION) --follow

# ── Data management ───────────────────────────────────────────────────────────

flush:
	@echo "Scanning $(TABLE)..."
	@ids=$$(aws dynamodb scan \
		--table-name $(TABLE) \
		--region $(REGION) \
		--query "Items[*].id.S" \
		--output json | python3 -c "import sys,json; [print(i) for i in json.load(sys.stdin)]"); \
	if [ -z "$$ids" ]; then \
		echo "Table already empty."; \
	else \
		echo "$$ids" | while read id; do \
			aws dynamodb delete-item \
				--table-name $(TABLE) \
				--region $(REGION) \
				--key "{\"id\":{\"S\":\"$$id\"}}"; \
			echo "Deleted $$id"; \
		done; \
		echo "Done."; \
	fi
