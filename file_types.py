"""
file_types.py - Centralized mappings for file-type aware commands.
"""

FILE_TYPE_MAPPINGS = {
    "photo": [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff"],
    "video": [".mp4", ".mkv", ".avi", ".mov", ".webm"],
    "music": [".mp3", ".wav", ".flac", ".aac", ".m4a"],
    "pdf": [".pdf"],
    "document": [".docx", ".doc", ".pdf", ".odt"],
    "spreadsheet": [".xlsx", ".xls", ".csv"],
    "presentation": [".pptx", ".ppt"],
    "archive": [".zip", ".rar", ".7z", ".tar", ".gz"],
    "code": [".py", ".cpp", ".c", ".java", ".js", ".ts", ".html", ".css", ".json", ".xml"]
}

FIND_TARGET_FILTERS = {
    "folder": "folder",
    "file": "file",
    "app": "app",
}
