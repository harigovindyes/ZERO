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

# Web tools
from tools.weather_tool import WeatherTool
from tools.web_reader import WebReaderTool
from tools.web_search import WebSearchTool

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

        # Web operations
        WeatherTool(),
        WebReaderTool(),
        WebSearchTool(),
    ]
    
    for tool in tools:
        # Unregister if it already exists (e.g. during a reload)
        tool_registry.unregister(tool.name)
        tool_registry.register(tool)
