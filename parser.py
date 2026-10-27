from file_types import FILE_TYPE_MAPPINGS, FIND_TARGET_FILTERS

def parse_command(raw_input: str) -> dict:
    """
    Parses the raw string input from the user into a structured format.

    Args:
        raw_input (str): The user input string.

    Returns:
        dict: A dictionary containing the 'command'.
    """
    if not raw_input:
        return {"command": "empty"}

    # Normalize input by stripping whitespace and converting to lowercase
    tokens = raw_input.strip().split()
    first_token = tokens[0].lower()
    normalized = raw_input.strip().lower()

    if first_token == "help":
        return {"command": "help"}
    elif first_token == "about":
        return {"command": "about"}
    elif first_token == "clear":
        return {"command": "clear"}
    elif normalized == "refresh apps" or normalized == "refresh":
        # Both "refresh" and "refresh apps" trigger an index rebuild
        return {"command": "refresh_apps"}
    elif normalized == "show more":
        return {"command": "show_more"}
    elif first_token == "exit":
        return {"command": "exit"}
    elif normalized.startswith("open "):
        # Extract the target by stripping the "open " prefix and any surrounding quotes
        path_str = raw_input.strip()[5:].strip()
        
        target_type = "any"
        allowed_extensions = None
        
        lower_path = path_str.lower()
        if lower_path.startswith("folder "):
            target_type = "folder"
            path_str = path_str[7:].strip()
        else:
            # Check for file-type keywords
            for keyword, extensions in FILE_TYPE_MAPPINGS.items():
                if lower_path.startswith(keyword + " "):
                    target_type = "file"
                    allowed_extensions = extensions
                    path_str = path_str[len(keyword) + 1:].strip()
                    break
            
        if path_str.startswith('"') and path_str.endswith('"'):
            path_str = path_str[1:-1]
        elif path_str.startswith("'") and path_str.endswith("'"):
            path_str = path_str[1:-1]
            
        args = {"target_type": target_type, "target": path_str}
        if allowed_extensions:
            args["allowed_extensions"] = allowed_extensions
            
        return {"command": "open", "args": args}
    elif normalized.startswith("create file "):
        name = raw_input.strip()[len("create file "):].strip().strip('"').strip("'")
        return {"command": "create_file", "args": name}
    elif normalized.startswith("create folder "):
        name = raw_input.strip()[len("create folder "):].strip().strip('"').strip("'")
        return {"command": "create_folder", "args": name}
    elif normalized.startswith("rename "):
        # Parse: rename [folder] <old_name> to <new_name>
        remainder = raw_input.strip()[len("rename "):].strip()
        target_type = "file"
        if remainder.lower().startswith("folder "):
            target_type = "folder"
            remainder = remainder[7:].strip()
            
        # Find the " to " separator (case-insensitive)
        remainder_lower = remainder.lower()
        separator = " to "
        sep_idx = remainder_lower.find(separator)
        if sep_idx == -1:
            # Malformed — missing "to" keyword
            return {"command": "rename_bad_syntax"}
        old_name = remainder[:sep_idx].strip().strip('"').strip("'")
        new_name = remainder[sep_idx + len(separator):].strip().strip('"').strip("'")
        return {"command": "rename", "args": {"target_type": target_type, "old_name": old_name, "new_name": new_name}}
    elif normalized.startswith("copy "):
        # Parse: copy [folder] <item> to <destination>
        remainder = raw_input.strip()[len("copy "):].strip()
        target_type = "file"
        if remainder.lower().startswith("folder "):
            target_type = "folder"
            remainder = remainder[7:].strip()
            
        remainder_lower = remainder.lower()
        separator = " to "
        sep_idx = remainder_lower.find(separator)
        if sep_idx == -1:
            return {"command": "copy_bad_syntax"}
        item_name = remainder[:sep_idx].strip().strip('"').strip("'")
        dest_name = remainder[sep_idx + len(separator):].strip().strip('"').strip("'")
        return {"command": "copy", "args": {"target_type": target_type, "item_name": item_name, "dest_name": dest_name}}
    elif normalized.startswith("move "):
        # Parse: move [folder] <item> to <destination>
        remainder = raw_input.strip()[len("move "):].strip()
        target_type = "file"
        if remainder.lower().startswith("folder "):
            target_type = "folder"
            remainder = remainder[7:].strip()
            
        remainder_lower = remainder.lower()
        separator = " to "
        sep_idx = remainder_lower.find(separator)
        if sep_idx == -1:
            return {"command": "move_bad_syntax"}
        item_name = remainder[:sep_idx].strip().strip('"').strip("'")
        dest_name = remainder[sep_idx + len(separator):].strip().strip('"').strip("'")
        return {"command": "move", "args": {"target_type": target_type, "item_name": item_name, "dest_name": dest_name}}
    elif normalized.startswith("delete "):
        # Parse: delete [folder] <item>
        remainder = raw_input.strip()[len("delete "):].strip()
        target_type = "file"
        if remainder.lower().startswith("folder "):
            target_type = "folder"
            remainder = remainder[7:].strip()
            
        target = remainder.strip().strip('"').strip("'")
        if not target:
            return {"command": "delete_bad_syntax"}
        return {"command": "delete", "args": {"target_type": target_type, "target": target}}
    elif normalized.startswith("find "):
        # Parse: find [<target-filter>|<file-type>] <query>
        # Supports built-in target filters plus the same file-type keywords
        # as the open command.
        path_str = raw_input.strip()[len("find "):].strip()

        target_type = "any"
        allowed_extensions = None

        lower_path = path_str.lower()
        for keyword, filter_type in FIND_TARGET_FILTERS.items():
            if lower_path.startswith(keyword + " "):
                target_type = filter_type
                path_str = path_str[len(keyword) + 1:].strip()
                break
        else:
            for keyword, extensions in FILE_TYPE_MAPPINGS.items():
                if lower_path.startswith(keyword + " "):
                    target_type = "file"
                    allowed_extensions = extensions
                    path_str = path_str[len(keyword) + 1:].strip()
                    break

        if path_str.startswith('"') and path_str.endswith('"'):
            path_str = path_str[1:-1]
        elif path_str.startswith("'") and path_str.endswith("'"):
            path_str = path_str[1:-1]

        if not path_str:
            return {"command": "find_bad_syntax"}

        args = {"target_type": target_type, "query": path_str}
        if allowed_extensions:
            args["allowed_extensions"] = allowed_extensions

        return {"command": "find", "args": args}
    elif normalized.startswith("info "):
        # Parse: info [<target-filter>|<file-type>] <query>
        path_str = raw_input.strip()[len("info "):].strip()

        target_type = "any"
        allowed_extensions = None

        lower_path = path_str.lower()
        for keyword, filter_type in FIND_TARGET_FILTERS.items():
            if lower_path.startswith(keyword + " "):
                target_type = filter_type
                path_str = path_str[len(keyword) + 1:].strip()
                break
        else:
            for keyword, extensions in FILE_TYPE_MAPPINGS.items():
                if lower_path.startswith(keyword + " "):
                    target_type = "file"
                    allowed_extensions = extensions
                    path_str = path_str[len(keyword) + 1:].strip()
                    break

        if path_str.startswith('"') and path_str.endswith('"'):
            path_str = path_str[1:-1]
        elif path_str.startswith("'") and path_str.endswith("'"):
            path_str = path_str[1:-1]

        if not path_str:
            return {"command": "info_bad_syntax"}

        args = {"target_type": target_type, "query": path_str}
        if allowed_extensions:
            args["allowed_extensions"] = allowed_extensions

        return {"command": "info", "args": args}
    else:
        # Unknown command
        return {"command": "unknown", "raw": raw_input}
