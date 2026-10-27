"""
selection_manager.py - Reusable interactive selection menu for ZERO.
"""

from typing import Any, Callable

def interactive_select(items: list, formatter: Callable[[Any, int], str], prompt_label: str = "I found multiple matches:") -> Any | None:
    """
    Displays an interactive, paginated selection menu for a list of items.
    
    Args:
        items: The complete list of matches.
        formatter: A function that takes an item and its 1-based index, and returns a formatted string.
        prompt_label: The header printed before the first page.
        
    Returns:
        The selected item, or None if the user cancels.
    """
    if not items:
        return None
        
    # --- Phase 2: Smart Auto-Selection ---
    if len(items) == 1:
        return items[0]
        
    first = items[0]
    second = items[1]
    
    def get_priority(item):
        if hasattr(item, 'relevance'):
            is_sys = getattr(item, 'is_system', False)
            return (0 if is_sys else 1, item.relevance)
        return None
        
    prio_first = get_priority(first)
    prio_second = get_priority(second)
    
    if prio_first is not None and prio_second is not None:
        if prio_first < prio_second:
            return first
    # -------------------------------------
        
    MAX_DISPLAY = 15
    current_page = 0
    total = len(items)
    
    def display_page(page: int):
        start = page * MAX_DISPLAY
        end = min(start + MAX_DISPLAY, total)
        
        if page == 0:
            print(prompt_label)
            print()
        else:
            print(f"Showing results {start + 1}–{end} of {total}")
            print()
            
        for idx in range(start, end):
            print(formatter(items[idx], idx + 1))
            
        if end < total:
            print('\n  Type "show more" to see additional results.')
        else:
            print('\n  End of results.')
        print()
        
    # Display the initial page
    display_page(0)
    
    while True:
        choice_str = input('Choose one (number, "show more", or "cancel"): ').strip().lower()
        print()
        
        if choice_str == "cancel":
            print("Operation cancelled.")
            print()
            return None
            
        elif choice_str == "show more":
            current_page += 1
            if current_page * MAX_DISPLAY < total:
                display_page(current_page)
            else:
                # User asked for more but we've hit the end
                current_page -= 1
                print("There are no additional search results.")
                print()
            continue
            
        else:
            try:
                choice_idx = int(choice_str) - 1
                if 0 <= choice_idx < total:
                    return items[choice_idx]
                else:
                    print('Please enter a valid number, "show more", or "cancel".')
                    print()
            except ValueError:
                print('Please enter a valid number, "show more", or "cancel".')
                print()
