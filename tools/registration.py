"""
tools/registration.py — Register all tools with the global registry.
"""

from core.tools import tool_registry

# File tools
from tools.file_tools import (
    FileSearchTool,
    NewestFileTool,
    FileOpenTool,
    FileInfoTool,
    FileCreateTool,
    FolderCreateTool,
    RenameTool,
    CopyTool,
    MoveTool,
    DeleteTool,
    ZipTool,
    UnzipTool,
    LargestFilesTool,
    FindDuplicatesTool,
    ReadFileTool,
    SummarizeFileTool,
)

# System tools
from tools.system_tools import (
    SystemInfoTool,
    VolumeSetTool,
    VolumeMuteTool,
    VolumeUnmuteTool,
    SystemLockTool,
    SystemSleepTool,
    SystemShutdownTool,
    SystemRestartTool,
    SystemHibernateTool,
    ScreenshotTool,
    ClipboardReadTool,
    ClipboardWriteTool,
    ClipboardClearTool,
    NetworkInfoTool,
    ProcessListTool,
    ProcessTopTool,
    ProcessCloseTool,
    RememberFactTool,
)

def register_all_tools():
    """Register all available tools in the global registry."""
    tools = [
        # File operations
        FileSearchTool(),
        NewestFileTool(),
        FileOpenTool(),
        FileInfoTool(),
        FileCreateTool(),
        FolderCreateTool(),
        RenameTool(),
        CopyTool(),
        MoveTool(),
        DeleteTool(),
        ZipTool(),
        UnzipTool(),
        LargestFilesTool(),
        FindDuplicatesTool(),
        ReadFileTool(),
        SummarizeFileTool(),

        # System operations
        SystemInfoTool(),
        VolumeSetTool(),
        VolumeMuteTool(),
        VolumeUnmuteTool(),
        SystemLockTool(),
        SystemSleepTool(),
        SystemShutdownTool(),
        SystemRestartTool(),
        SystemHibernateTool(),
        ScreenshotTool(),
        ClipboardReadTool(),
        ClipboardWriteTool(),
        ClipboardClearTool(),
        NetworkInfoTool(),
        ProcessListTool(),
        ProcessTopTool(),
        ProcessCloseTool(),
        RememberFactTool(),
    ]
    
    for tool in tools:
        # Unregister if it already exists (e.g. during a reload)
        tool_registry.unregister(tool.name)
        tool_registry.register(tool)
