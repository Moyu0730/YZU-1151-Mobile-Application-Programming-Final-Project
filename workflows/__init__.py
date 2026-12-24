"""Built workflows available to the web backend and DevUI."""

from agent_framework import FunctionalWorkflow, Workflow

from workflows.paper_pipeline import paper_pipeline

WORKFLOWS: list[Workflow | FunctionalWorkflow] = [paper_pipeline.build()]
