"""Function tools shared by the main agent and the paper agents."""

from agent_framework import FunctionTool

from tools.citation import format_ieee_citation
from tools.fake_data import generate_fake_data
from tools.image_input import read_image

TOOLS: list[FunctionTool] = [read_image, generate_fake_data, format_ieee_citation]
