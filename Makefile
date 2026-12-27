AT_REF := 563545afa248858eec1185d2da8c7ed74c9517ee
AT_CONTEXT ?= https://github.com/agentscope-ai/AgentTeams.git\#$(AT_REF)
AT_SOURCE ?= ../AgentTeams
IMAGE ?= agentteams/agentteams-harness-qoder:local
CONTROLLER_IMAGE ?=
PYTHON ?= python3

.PHONY: test build
test:
	AT_SOURCE="$(AT_SOURCE)" PYTHONPATH="src:$(AT_SOURCE)/shared/lib" $(PYTHON) -m unittest discover -s tests -v

build:
	@test -n "$(CONTROLLER_IMAGE)" || { echo 'Set CONTROLLER_IMAGE to the image built from the matching Core commit' >&2; exit 1; }
	docker build --build-context at="$(AT_CONTEXT)" --build-arg CONTROLLER_IMAGE="$(CONTROLLER_IMAGE)" -t "$(IMAGE)" .
