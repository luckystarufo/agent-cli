"""Tool registry - collects all tool definitions and handlers."""

from agentcli.tools.read import TOOL_DEF as READ_DEF, handle as read_handle
from agentcli.tools.write import TOOL_DEF as WRITE_DEF, handle as write_handle
from agentcli.tools.edit import TOOL_DEF as EDIT_DEF, handle as edit_handle
from agentcli.tools.bash_tool import TOOL_DEF as BASH_DEF, handle as bash_handle
from agentcli.tools.glob_tool import TOOL_DEF as GLOB_DEF, handle as glob_handle
from agentcli.tools.grep_tool import TOOL_DEF as GREP_DEF, handle as grep_handle
from agentcli.tools.web_fetch import TOOL_DEF as FETCH_DEF, handle as fetch_handle
from agentcli.tools.web_search import TOOL_DEF as SEARCH_DEF, handle as search_handle
from agentcli.tools.notebook_edit import TOOL_DEF as NB_DEF, handle as nb_handle
from agentcli.tools.task_manager import (
    TASK_CREATE_DEF, task_create_handle,
    TASK_UPDATE_DEF, task_update_handle,
    TASK_GET_DEF, task_get_handle,
    TASK_LIST_DEF, task_list_handle,
)
from agentcli.tools.task_agent import TASK_TOOL_DEF, handle as task_handle
from agentcli.tools.skill_tool import SKILL_TOOL_DEF, handle as skill_handle
from agentcli.tools.task_output import TASK_OUTPUT_DEF, handle as task_output_handle

TOOLS = [
    READ_DEF, WRITE_DEF, EDIT_DEF, BASH_DEF,
    GLOB_DEF, GREP_DEF, FETCH_DEF, SEARCH_DEF, NB_DEF,
    TASK_CREATE_DEF, TASK_UPDATE_DEF, TASK_GET_DEF, TASK_LIST_DEF,
    TASK_TOOL_DEF, SKILL_TOOL_DEF, TASK_OUTPUT_DEF,
]

TOOL_HANDLERS = {
    "read_file": read_handle,
    "write_file": write_handle,
    "edit_file": edit_handle,
    "bash": bash_handle,
    "glob": glob_handle,
    "grep": grep_handle,
    "web_fetch": fetch_handle,
    "web_search": search_handle,
    "notebook_edit": nb_handle,
    "task_create": task_create_handle,
    "task_update": task_update_handle,
    "task_get": task_get_handle,
    "task_list": task_list_handle,
    "task": task_handle,
    "skill": skill_handle,
    "task_output": task_output_handle,
}

# Tools that are read-only and don't need permission prompts
READ_ONLY_TOOLS = {"read_file", "glob", "grep", "web_fetch", "web_search"}
