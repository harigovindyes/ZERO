from commands import (
    help_command,
    clear_command,
    exit_command,
    open_command,
    refresh_apps_command,
    create_file_command,
    create_folder_command,
    rename_command,
    copy_command,
    move_command,
    delete_command,
    show_more_command,
    about_command,
    find_command,
    info_command
)
from logger import log_error

def execute_command(parsed_cmd: dict) -> bool:
    """
    Executes the command based on the parsed input structure.
    
    Args:
        parsed_cmd (dict): The parsed command dictionary from parser.py.
        
    Returns:
        bool: True if the assistant should continue running, False if it should exit.
    """
    cmd = parsed_cmd.get("command")

    if cmd == "empty":
        # Do nothing on empty input
        return True
        
    elif cmd == "help":
        help_command()
        return True
        
    elif cmd == "about":
        about_command()
        return True
        
    elif cmd == "clear":
        clear_command()
        return True
        
    elif cmd == "refresh_apps":
        refresh_apps_command()
        return True

    elif cmd == "show_more":
        show_more_command()
        return True

    elif cmd == "open":
        open_command(parsed_cmd.get("args", {}))
        return True

    elif cmd == "create_file":
        create_file_command(parsed_cmd.get("args", ""))
        return True

    elif cmd == "create_folder":
        create_folder_command(parsed_cmd.get("args", ""))
        return True

    elif cmd == "rename":
        args = parsed_cmd.get("args", {})
        rename_command(args.get("target_type", "file"), args.get("old_name", ""), args.get("new_name", ""))
        return True

    elif cmd == "rename_bad_syntax":
        print("Usage: rename [folder] <old_name> to <new_name>")
        print('Example: rename notes.txt to physics_notes.txt')
        print()
        return True

    elif cmd == "copy":
        args = parsed_cmd.get("args", {})
        copy_command(args.get("target_type", "file"), args.get("item_name", ""), args.get("dest_name", ""))
        return True

    elif cmd == "copy_bad_syntax":
        print("Usage: copy [folder] <item> to <destination>")
        print('Example: copy notes.txt to Downloads')
        print()
        return True

    elif cmd == "move":
        args = parsed_cmd.get("args", {})
        move_command(args.get("target_type", "file"), args.get("item_name", ""), args.get("dest_name", ""))
        return True

    elif cmd == "move_bad_syntax":
        print("Usage: move [folder] <item> to <destination>")
        print('Example: move report.pdf to Documents')
        print()
        return True

    elif cmd == "delete":
        args = parsed_cmd.get("args", {})
        delete_command(args.get("target_type", "file"), args.get("target", ""))
        return True

    elif cmd == "delete_bad_syntax":
        print("Usage: delete [folder] <item>")
        print('Example: delete notes.txt')
        print()
        return True

    elif cmd == "find":
        find_command(parsed_cmd.get("args", {}))
        return True

    elif cmd == "find_bad_syntax":
        print("Usage: find [folder|file|app|file-type] <query>")
        print('Example: find report')
        print('Example: find folder 99')
        print('Example: find photo sunset')
        print()
        return True

    elif cmd == "info":
        info_command(parsed_cmd.get("args", {}))
        return True

    elif cmd == "info_bad_syntax":
        print("Usage: info [folder|file|app|file-type] <query>")
        print('Example: info report.pdf')
        print('Example: info folder Projects')
        print('Example: info app chrome')
        print()
        return True

    elif cmd == "exit":
        exit_command()
        return False
        
    elif cmd == "unknown":
        raw = parsed_cmd.get("raw", "")
        print("Unknown command.")
        print('Type "help" to see available commands.')
        print()
        log_error(f"Unknown command attempted: '{raw}'")
        return True
        
    else:
        # Fallback for completely unrecognized state
        print("Unknown command.")
        print('Type "help" to see available commands.')
        print()
        log_error(f"Unrecognized state in executor: {parsed_cmd}")
        return True
