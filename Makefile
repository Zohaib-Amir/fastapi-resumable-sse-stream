.PHONY: test demo down

# pytest (server) and vitest (hook), each in its own container
test:
	docker compose run --rm --build server-tests
	docker compose run --rm --build web-tests

# demo page on http://localhost:8000 (Ctrl+C to stop)
demo:
	docker compose up --build app

down:
	docker compose down -v
