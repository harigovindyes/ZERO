"""
tools/file_tools.py — File system tools for ZERO.

Wraps existing search_engine, creator, rename/copy/move/delete managers
into the structured tool system.
"""

from __future__ import annotations

import os
import shutil
import zipfile
import datetime
from pathlib import Path
from typing import Any

from core.tools import Tool, ToolParameter, ToolResult, ToolResultStatus, SafetyLevel
from logger import logger


# ------------------------------------------------------------------ #
# File Search Tool                                                     #
# ------------------------------------------------------------------ #

class FileSearchTool(Tool):
    """Searches for files and folders across user directories."""

    @property
    def name(self) -> str:
        return "find"

    @property
    def description(self) -> str:
        return "Search for files, folders, and applications by name with ranked results."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("query", "The search term", required=True),
            ToolParameter("target_type", "Filter: 'file', 'folder', 'app', or 'any'",
                          default="any", required=False,
                          enum=["file", "folder", "app", "any"]),
            ToolParameter("allowed_extensions", "Optional extension filter (e.g. ['.pdf'])",
                          type="list", required=False),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        from search_engine import search_all, display_results
        from app_launcher import search_applications

        query = params.get("query", "").strip()
        target_type = params.get("target_type", "any")
        allowed_extensions = params.get("allowed_extensions")

        if not query:
            return ToolResult(
                status=ToolResultStatus.INVALID_ARGUMENT,
                error="No search query provided.",
            )

        # Application search
        app_matches = []
        if target_type in ("any", "app") and not allowed_extensions:
            app_matches = search_applications(query)

        # File/folder search
        fs_results = []
        if target_type != "app":
            fs_results = search_all(query, filter_type=target_type,
                                    allowed_extensions=allowed_extensions)

        if not app_matches and not fs_results:
            return ToolResult(
                status=ToolResultStatus.NOT_FOUND,
                message=f'No results found for "{query}".',
            )

        # Format output
        output_lines = []
        if app_matches:
            output_lines.append(f'Applications matching "{query}":')
            output_lines.append("")
            for idx, app in enumerate(app_matches, 1):
                output_lines.append(f"  {idx}. 🚀 {app['display_name']}")
            output_lines.append("")

        if fs_results:
            label = f'Files and folders matching "{query}":'
            if target_type == "folder":
                label = f'Folders matching "{query}":'
            elif target_type == "file" or allowed_extensions:
                label = f'Files matching "{query}":'
            display_results(fs_results, prompt_label=label)

        return ToolResult(
            status=ToolResultStatus.SUCCESS,
            message="\n".join(output_lines) if output_lines else "",
            data={
                "app_count": len(app_matches),
                "fs_count": len(fs_results),
                "apps": app_matches,
                "fs_results": fs_results,
            },
        )


# ------------------------------------------------------------------ #
# Newest Matching File Tool                                            #
# ------------------------------------------------------------------ #

class NewestFileTool(Tool):
    """
    Finds the most recently modified file matching a search term.

    Exists so multi-step requests ("find my notes and open the newest one") can
    be satisfied with a deterministic tool pipeline instead of several slow
    LLM rounds.
    """

    @property
    def name(self) -> str:
        return "find_newest"

    @property
    def description(self) -> str:
        return "Find the most recently modified file matching a search term."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("query", "The search term", required=True),
            ToolParameter("target_type", "Filter: 'file' (default) or 'folder'",
                          default="file", required=False, enum=["file", "folder"]),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        from search_engine import search_all

        query = (params.get("query") or "").strip()
        target_type = params.get("target_type", "file") or "file"

        if not query:
            return ToolResult(
                status=ToolResultStatus.INVALID_ARGUMENT,
                error="No search query provided.",
            )

        results = search_all(query, filter_type=target_type)
        if not results:
            return ToolResult(
                status=ToolResultStatus.NOT_FOUND,
                message=f'No results found for "{query}".',
            )

        def _mtime(result) -> float:
            try:
                return result.path.stat().st_mtime
            except OSError:
                return 0.0

        newest = max(results, key=_mtime)
        modified = datetime.datetime.fromtimestamp(_mtime(newest)).strftime("%Y-%m-%d %H:%M")
        count = len(results)

        logger.info(
            f"find_newest: query='{query}' matches={count} newest='{newest.path.name}'"
        )

        return ToolResult(
            status=ToolResultStatus.SUCCESS,
            message=(
                f'Found {count} match(es) for "{query}".\n'
                f'The newest one is "{newest.path.name}" (modified {modified}).\n'
                f"  {newest.path}"
            ),
            data={
                "path": str(newest.path),
                "name": newest.path.name,
                "modified": modified,
                "match_count": count,
                "is_dir": bool(newest.is_dir),
            },
        )


# ------------------------------------------------------------------ #
# File Open Tool                                                       #
# ------------------------------------------------------------------ #

class FileOpenTool(Tool):
    """Opens files, folders, or applications."""

    @property
    def name(self) -> str:
        return "open"

    @property
    def description(self) -> str:
        return "Open a file, folder, or application by name."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("target", "Name or path to open", required=False),
            ToolParameter("target_type", "Filter: 'file', 'folder', 'app', or 'any'",
                          default="any", required=False,
                          enum=["file", "folder", "app", "any"]),
            ToolParameter("allowed_extensions", "Optional extension filter",
                          type="list", required=False),
            ToolParameter("path", "Exact path to open (skips the search)", required=False),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        # Direct path open: skips the search entirely. Used by multi-step tasks
        # (e.g. "find my notes and open the newest one") that already resolved a
        # concrete path through another tool.
        direct_path = params.get("path")
        if direct_path:
            from commands import _launch_path
            candidate = Path(direct_path)
            if not candidate.exists():
                return ToolResult(
                    status=ToolResultStatus.NOT_FOUND,
                    error=f'File not found: "{candidate}".',
                )
            try:
                logger.info(f"Opening path: {candidate}")
                _launch_path(candidate)
                return ToolResult(
                    status=ToolResultStatus.SUCCESS,
                    message=f'✓ Opening "{candidate.name}"...',
                    data={"path": str(candidate)},
                )
            except Exception as e:
                logger.error(f"Failed to open '{candidate}': {e}")
                return ToolResult(
                    status=ToolResultStatus.EXECUTION_ERROR,
                    error=f'Failed to open "{candidate.name}": {e}',
                )

        # Delegate to existing open_command which handles all logic
        from commands import open_command
        args = {
            "target": params.get("target", ""),
            "target_type": params.get("target_type", "any"),
        }
        if params.get("allowed_extensions"):
            args["allowed_extensions"] = params["allowed_extensions"]

        # The existing open_command prints directly to stdout
        # We wrap it to capture output
        open_command(args)

        return ToolResult(
            status=ToolResultStatus.SUCCESS,
            message="",  # Output was printed directly
            data={"path": None},
        )


# ------------------------------------------------------------------ #
# File Info Tool                                                       #
# ------------------------------------------------------------------ #

class FileInfoTool(Tool):
    """Displays detailed information about a file, folder, or application."""

    @property
    def name(self) -> str:
        return "info"

    @property
    def description(self) -> str:
        return "Show detailed information about a file, folder, or application."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("query", "Name to look up", required=True),
            ToolParameter("target_type", "Filter type",
                          default="any", required=False,
                          enum=["file", "folder", "app", "any"]),
            ToolParameter("allowed_extensions", "Optional extension filter",
                          type="list", required=False),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        from commands import info_command
        args = {
            "query": params.get("query", ""),
            "target_type": params.get("target_type", "any"),
        }
        if params.get("allowed_extensions"):
            args["allowed_extensions"] = params["allowed_extensions"]
        info_command(args)
        return ToolResult(status=ToolResultStatus.SUCCESS, message="")


# ------------------------------------------------------------------ #
# File/Folder Create Tools                                             #
# ------------------------------------------------------------------ #

class FileCreateTool(Tool):
    @property
    def name(self) -> str:
        return "create_file"

    @property
    def description(self) -> str:
        return "Create a new file on the Desktop."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [ToolParameter("name", "Name of the file to create", required=True)]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        from creator import create_file
        name = params.get("name", "").strip()
        if not name:
            return ToolResult(status=ToolResultStatus.INVALID_ARGUMENT,
                              error="No file name provided.")
        success, message = create_file(name)
        return ToolResult(
            status=ToolResultStatus.SUCCESS if success else ToolResultStatus.EXECUTION_ERROR,
            message=message,
        )


class FolderCreateTool(Tool):
    @property
    def name(self) -> str:
        return "create_folder"

    @property
    def description(self) -> str:
        return "Create a new folder on the Desktop."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [ToolParameter("name", "Name of the folder to create", required=True)]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        from creator import create_folder
        name = params.get("name", "").strip()
        if not name:
            return ToolResult(status=ToolResultStatus.INVALID_ARGUMENT,
                              error="No folder name provided.")
        success, message = create_folder(name)
        return ToolResult(
            status=ToolResultStatus.SUCCESS if success else ToolResultStatus.EXECUTION_ERROR,
            message=message,
        )


# ------------------------------------------------------------------ #
# File Management Tools (Rename, Copy, Move, Delete)                   #
# ------------------------------------------------------------------ #

class RenameTool(Tool):
    @property
    def name(self) -> str:
        return "rename"

    @property
    def description(self) -> str:
        return "Rename a file or folder."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("old_name", "Current name to find", required=True),
            ToolParameter("new_name", "New name", required=True),
            ToolParameter("target_type", "Filter: 'file', 'folder', or 'any'",
                          default="any", required=False),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        from rename_manager import rename_item
        rename_item(
            params.get("target_type", "any"),
            params.get("old_name", ""),
            params.get("new_name", ""),
        )
        return ToolResult(status=ToolResultStatus.SUCCESS, message="")


class CopyTool(Tool):
    @property
    def name(self) -> str:
        return "copy"

    @property
    def description(self) -> str:
        return "Copy a file or folder to a destination."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("item_name", "Item to copy", required=True),
            ToolParameter("dest_name", "Destination folder", required=True),
            ToolParameter("target_type", "Filter type", default="any", required=False),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        from copy_manager import copy_item
        copy_item(
            params.get("target_type", "any"),
            params.get("item_name", ""),
            params.get("dest_name", ""),
        )
        return ToolResult(status=ToolResultStatus.SUCCESS, message="")


class MoveTool(Tool):
    @property
    def name(self) -> str:
        return "move"

    @property
    def description(self) -> str:
        return "Move a file or folder to a destination."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("item_name", "Item to move", required=True),
            ToolParameter("dest_name", "Destination folder", required=True),
            ToolParameter("target_type", "Filter type", default="any", required=False),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        from move_manager import move_item
        move_item(
            params.get("target_type", "any"),
            params.get("item_name", ""),
            params.get("dest_name", ""),
        )
        return ToolResult(status=ToolResultStatus.SUCCESS, message="")


class DeleteTool(Tool):
    @property
    def name(self) -> str:
        return "delete"

    @property
    def description(self) -> str:
        return "Delete a file or folder (moves to Recycle Bin by default)."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("target", "Item to delete", required=True),
            ToolParameter("target_type", "Filter type", default="any", required=False),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.DESTRUCTIVE

    def execute(self, **params) -> ToolResult:
        from delete_manager import delete_item
        delete_item(
            params.get("target_type", "any"),
            params.get("target", ""),
        )
        return ToolResult(status=ToolResultStatus.SUCCESS, message="")


# ------------------------------------------------------------------ #
# Archive Tools                                                        #
# ------------------------------------------------------------------ #

class ZipTool(Tool):
    @property
    def name(self) -> str:
        return "zip"

    @property
    def description(self) -> str:
        return "Create a ZIP archive from files or folders."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("source", "File or folder to zip", required=True),
            ToolParameter("output", "Output ZIP filename (optional)", required=False),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        from search_engine import search_all

        source_name = params.get("source", "").strip()
        if not source_name:
            return ToolResult(status=ToolResultStatus.INVALID_ARGUMENT,
                              error="No source specified.")

        # Find the source
        results = search_all(source_name, filter_type="any")
        if not results:
            return ToolResult(status=ToolResultStatus.NOT_FOUND,
                              message=f'Nothing matching "{source_name}" was found.')

        source_path = results[0].path
        output_name = params.get("output", "")
        if not output_name:
            output_name = source_path.stem + ".zip"

        output_path = source_path.parent / output_name

        try:
            with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zf:
                if source_path.is_dir():
                    for root, dirs, files in os.walk(source_path):
                        for file in files:
                            fp = Path(root) / file
                            zf.write(fp, fp.relative_to(source_path.parent))
                else:
                    zf.write(source_path, source_path.name)

            return ToolResult(
                status=ToolResultStatus.SUCCESS,
                message=f'✓ Created archive "{output_name}"',
                data={"output_path": str(output_path)},
            )
        except Exception as e:
            return ToolResult(status=ToolResultStatus.EXECUTION_ERROR,
                              error=str(e))


class UnzipTool(Tool):
    @property
    def name(self) -> str:
        return "unzip"

    @property
    def description(self) -> str:
        return "Extract a ZIP archive."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("source", "ZIP file to extract", required=True),
            ToolParameter("destination", "Where to extract (optional)", required=False),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.MODIFYING

    def execute(self, **params) -> ToolResult:
        from search_engine import search_all

        source_name = params.get("source", "").strip()
        if not source_name:
            return ToolResult(status=ToolResultStatus.INVALID_ARGUMENT,
                              error="No archive specified.")

        results = search_all(source_name, filter_type="file",
                             allowed_extensions=[".zip"])
        if not results:
            return ToolResult(status=ToolResultStatus.NOT_FOUND,
                              message=f'No ZIP file matching "{source_name}" was found.')

        source_path = results[0].path
        dest = params.get("destination", "")
        if dest:
            dest_results = search_all(dest, filter_type="folder")
            dest_path = dest_results[0].path if dest_results else source_path.parent / dest
        else:
            dest_path = source_path.parent / source_path.stem

        try:
            dest_path.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(source_path, 'r') as zf:
                zf.extractall(dest_path)

            return ToolResult(
                status=ToolResultStatus.SUCCESS,
                message=f'✓ Extracted "{source_path.name}" to "{dest_path.name}"',
                data={"extracted_to": str(dest_path)},
            )
        except Exception as e:
            return ToolResult(status=ToolResultStatus.EXECUTION_ERROR,
                              error=str(e))


# ------------------------------------------------------------------ #
# Analysis Tools                                                       #
# ------------------------------------------------------------------ #

class LargestFilesTool(Tool):
    @property
    def name(self) -> str:
        return "largest_files"

    @property
    def description(self) -> str:
        return "Find the largest files in a directory."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("target", "Directory to analyze (e.g., 'Downloads')",
                          required=False, default=""),
            ToolParameter("count", "Number of files to show",
                          type="integer", required=False, default=10),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        target = params.get("target", "").strip()
        count = params.get("count", 10)
        if isinstance(count, str):
            try:
                count = int(count)
            except ValueError:
                count = 10

        # Resolve target directory
        if target:
            from search_engine import search_all
            results = search_all(target, filter_type="folder")
            if results:
                scan_dir = results[0].path
            else:
                # Try common directories
                home = Path.home()
                candidate = home / target
                if candidate.exists():
                    scan_dir = candidate
                else:
                    return ToolResult(
                        status=ToolResultStatus.NOT_FOUND,
                        message=f'Folder "{target}" not found.',
                    )
        else:
            scan_dir = Path.home()

        # Scan
        file_sizes = []
        try:
            for root, dirs, files in os.walk(scan_dir):
                # Skip heavy dirs
                dirs[:] = [d for d in dirs if d.lower() not in {
                    "node_modules", ".git", "__pycache__", "venv",
                    ".venv", "appdata", "programdata"
                }]
                for fname in files:
                    fp = Path(root) / fname
                    try:
                        size = fp.stat().st_size
                        file_sizes.append((fp, size))
                    except OSError:
                        pass
        except OSError:
            pass

        file_sizes.sort(key=lambda x: x[1], reverse=True)
        top = file_sizes[:count]

        if not top:
            return ToolResult(
                status=ToolResultStatus.NOT_FOUND,
                message=f'No files found in "{scan_dir.name}".',
            )

        # Format output
        lines = [f'Largest files in "{scan_dir.name}":']
        lines.append("")
        for idx, (fp, size) in enumerate(top, 1):
            size_str = _format_size(size)
            try:
                rel = fp.relative_to(Path.home())
            except ValueError:
                rel = fp
            lines.append(f"  {idx}. {rel}  ({size_str})")
        lines.append("")

        print("\n".join(lines))

        return ToolResult(
            status=ToolResultStatus.SUCCESS,
            message="",
            data={"count": len(top), "directory": str(scan_dir)},
        )


class FindDuplicatesTool(Tool):
    @property
    def name(self) -> str:
        return "find_duplicates"

    @property
    def description(self) -> str:
        return "Find duplicate files based on size and name."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("target", "Directory to scan", required=False, default=""),
            ToolParameter("type", "File type filter", required=False, default=""),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    @property
    def timeout_seconds(self) -> float:
        return 60.0

    def execute(self, **params) -> ToolResult:
        from file_types import FILE_TYPE_MAPPINGS

        target = params.get("target", "").strip()
        file_type = params.get("type", "").strip()

        # Resolve scan directory
        if target:
            from search_engine import search_all
            results = search_all(target, filter_type="folder")
            scan_dir = results[0].path if results else Path.home() / target
        else:
            scan_dir = Path.home()

        if not scan_dir.exists():
            return ToolResult(status=ToolResultStatus.NOT_FOUND,
                              message=f'Directory "{target}" not found.')

        # Determine extension filter
        allowed = None
        if file_type:
            file_type_lower = file_type.lower()
            for key, exts in FILE_TYPE_MAPPINGS.items():
                if file_type_lower in key or key in file_type_lower:
                    allowed = set(exts)
                    break

        # Scan for duplicates by (name, size)
        seen = {}  # (name, size) -> list of paths
        try:
            for root, dirs, files in os.walk(scan_dir):
                dirs[:] = [d for d in dirs if d.lower() not in {
                    "node_modules", ".git", "__pycache__", "venv", ".venv"
                }]
                for fname in files:
                    fp = Path(root) / fname
                    if allowed:
                        if fp.suffix.lower() not in allowed:
                            continue
                    try:
                        size = fp.stat().st_size
                        key = (fname.lower(), size)
                        if key not in seen:
                            seen[key] = []
                        seen[key].append(fp)
                    except OSError:
                        pass
        except OSError:
            pass

        duplicates = {k: v for k, v in seen.items() if len(v) > 1}

        if not duplicates:
            return ToolResult(
                status=ToolResultStatus.SUCCESS,
                message="No duplicate files found.",
            )

        lines = [f"Found {len(duplicates)} group(s) of duplicate files:"]
        lines.append("")
        for idx, ((name, size), paths) in enumerate(
                list(duplicates.items())[:20], 1):
            lines.append(f"  Group {idx}: {name} ({_format_size(size)})")
            for p in paths:
                try:
                    rel = p.relative_to(Path.home())
                except ValueError:
                    rel = p
                lines.append(f"    • {rel}")
            lines.append("")

        print("\n".join(lines))

        return ToolResult(
            status=ToolResultStatus.SUCCESS,
            message="",
            data={"groups": len(duplicates)},
        )


# ------------------------------------------------------------------ #
# Helpers                                                              #
# ------------------------------------------------------------------ #

def _format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 ** 2:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 ** 3:
        return f"{size_bytes / (1024 ** 2):.1f} MB"
    else:
        return f"{size_bytes / (1024 ** 3):.2f} GB"

# ------------------------------------------------------------------ #
# File Reading & Summarization Tools                                   #
# ------------------------------------------------------------------ #

class ReadFileTool(Tool):
    @property
    def name(self) -> str:
        return "read_file"

    @property
    def description(self) -> str:
        return "Read the text contents of a file (up to a limit)."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("target", "Name or path of the file to read", required=True),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        from search_engine import search_all
        
        target = params.get("target", "").strip()
        if not target:
            return ToolResult(status=ToolResultStatus.INVALID_ARGUMENT, error="No file specified.")
            
        results = search_all(target, filter_type="file")
        if not results:
            return ToolResult(status=ToolResultStatus.NOT_FOUND, message=f'File "{target}" not found.')
            
        file_path = results[0].path
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read(50000) # Read up to 50k chars to prevent memory explosion
            if len(content) == 50000:
                content += "\n...[TRUNCATED: FILE TOO LARGE]..."
                
            return ToolResult(
                status=ToolResultStatus.SUCCESS,
                message=f'Read contents of {file_path.name}',
                data={"filename": file_path.name, "content": content}
            )
        except UnicodeDecodeError:
            return ToolResult(
                status=ToolResultStatus.UNSUPPORTED,
                error=f"File {file_path.name} is binary or unsupported text format."
            )
        except Exception as e:
            return ToolResult(
                status=ToolResultStatus.EXECUTION_ERROR,
                error=f"Could not read {file_path.name}: {e}"
            )

class SummarizeFileTool(Tool):
    @property
    def name(self) -> str:
        return "summarize_file"

    @property
    def description(self) -> str:
        return "Summarize the contents of a text file."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter("target", "Name or path of the file to summarize", required=True),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        from search_engine import search_all
        from core.llm import get_llm_provider
        
        target = params.get("target", "").strip()
        if not target:
            return ToolResult(status=ToolResultStatus.INVALID_ARGUMENT, error="No file specified.")
            
        results = search_all(target, filter_type="file")
        if not results:
            return ToolResult(status=ToolResultStatus.NOT_FOUND, message=f'File "{target}" not found.')
            
        file_path = results[0].path
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read(25000) # Give the LLM a reasonable chunk
            
            provider = get_llm_provider()
            prompt = f"Please summarize the following document ({file_path.name}):\n\n{content}"
            # Send a direct query (no tools provided)
            resp = provider.generate_response(
                "You are a helpful summarization assistant.",
                [{"role": "user", "content": prompt}],
                []
            )
            
            return ToolResult(
                status=ToolResultStatus.SUCCESS,
                message=f"Summary of {file_path.name}:\n{resp.message}",
                data={"summary": resp.message}
            )
        except UnicodeDecodeError:
            return ToolResult(
                status=ToolResultStatus.UNSUPPORTED,
                error=f"File {file_path.name} is binary or unsupported text format."
            )
        except Exception as e:
            return ToolResult(
                status=ToolResultStatus.EXECUTION_ERROR,
                error=f"Could not summarize {file_path.name}: {e}"
            )
