import platform
import sys
from pathlib import Path


def _read_key():
    """Read a single keypress, returning special keys as names.
    Returns: str - single char or 'up', 'down', 'enter', 'backspace', 'q'
    """
    if platform.system() == "Windows":
        import msvcrt

        ch = msvcrt.getwch()
        if ch in ("\r", "\n"):
            return "enter"
        if ch == "\x08" or ch == "\x7f":
            return "backspace"
        if ch in ("\x00", "\xe0"):  # special key prefix on Windows
            ch2 = msvcrt.getwch()
            if ch2 == "H":
                return "up"
            if ch2 == "P":
                return "down"
            return None
        return ch
    else:
        import termios
        import tty

        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            ch = sys.stdin.read(1)
            if ch == "\r" or ch == "\n":
                return "enter"
            if ch == "\x7f" or ch == "\x08":
                return "backspace"
            if ch == "\x1b":  # escape sequence
                ch2 = sys.stdin.read(1)
                if ch2 == "[":
                    ch3 = sys.stdin.read(1)
                    if ch3 == "A":
                        return "up"
                    if ch3 == "B":
                        return "down"
                return None
            return ch
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)


def _clear_lines(n):
    """Move cursor up n lines and clear them."""
    for _ in range(n):
        sys.stdout.write("\x1b[A")  # move up
        sys.stdout.write("\x1b[2K")  # clear line
    sys.stdout.flush()


def browse_directory(start_path):
    """Interactive directory browser with arrow-key navigation and multi-select.

    Args:
        start_path: Root directory to start browsing from

    Returns:
        list[str] - one or more selected directory paths, or None if cancelled
    """
    current_path = Path(start_path)
    selected_idx = 0
    page_size = 15
    scroll_offset = 0
    selected_set = []  # ordered list of selected folder paths (str)

    while True:
        # Get subdirectories of current path
        try:
            subdirs = sorted(
                [d for d in current_path.iterdir() if d.is_dir()], key=lambda d: d.name.lower()
            )
        except PermissionError:
            print("\n   ⚠️  Permission denied. Going back...")
            current_path = current_path.parent
            selected_idx = 0
            scroll_offset = 0
            continue

        # Build menu items
        items = []
        if selected_set:
            action_label = f"✅ DONE — {len(selected_set)} folder(s) selected"
        else:
            action_label = "✅ SELECT THIS FOLDER"
        items.append((action_label, "select"))
        if current_path != Path(start_path):
            items.append(("⬆️  ../ (go up)", "up"))
        for d in subdirs:
            marker = " [✓]" if str(d) in selected_set else ""
            items.append((f"📁 {d.name}{marker}", str(d)))

        # Clamp selection
        if selected_idx >= len(items):
            selected_idx = len(items) - 1
        selected_idx = max(selected_idx, 0)

        # Adjust scroll so selected item is visible
        scroll_offset = min(scroll_offset, selected_idx)
        if selected_idx >= scroll_offset + page_size:
            scroll_offset = selected_idx - page_size + 1

        visible_items = items[scroll_offset : scroll_offset + page_size]

        # Render
        lines = []
        rel_path = str(current_path)
        try:
            rel_path = str(current_path.relative_to(start_path))
            if rel_path == ".":
                rel_path = "(library root)"
            else:
                rel_path = f"/{rel_path}"
        except ValueError:
            pass

        lines.append(f"\n   📂 Browsing: {rel_path}")
        lines.append(f"   📍 Full path: {current_path}")
        lines.append("   ↑↓ navigate | Enter = open folder | Space = select/deselect | 'q' cancel")
        lines.append("   " + "─" * 50)

        for i, (label, _action) in enumerate(visible_items):
            global_idx = i + scroll_offset
            if global_idx == selected_idx:
                lines.append(f"   ▶ {label}")
            else:
                lines.append(f"     {label}")

        if scroll_offset > 0:
            lines.append(f"   ↑ ({scroll_offset} more above)")
        remaining_below = len(items) - scroll_offset - page_size
        if remaining_below > 0:
            lines.append(f"   ↓ ({remaining_below} more below)")

        lines.append("")

        output = "\n".join(lines)
        sys.stdout.write(output)
        sys.stdout.flush()

        # Read key
        key = _read_key()

        # Clear the rendered block before re-rendering
        line_count = len(lines)
        _clear_lines(line_count)

        if key == "up":
            if selected_idx > 0:
                selected_idx -= 1
        elif key == "down":
            if selected_idx < len(items) - 1:
                selected_idx += 1
        elif key == " ":
            # Space toggles selection on a folder item (not on 'select' or 'up')
            _label, action = items[selected_idx]
            if action not in ("select", "up"):
                if action in selected_set:
                    selected_set.remove(action)
                else:
                    selected_set.append(action)
        elif key == "enter":
            _label, action = items[selected_idx]
            if action == "select":
                if selected_set:
                    return selected_set  # multi-select confirmed
                else:
                    return [str(current_path)]  # single: current folder
            elif action == "up":
                current_path = current_path.parent
                selected_idx = 0
                scroll_offset = 0
            else:
                # Navigate into subfolder
                current_path = Path(action)
                selected_idx = 0
                scroll_offset = 0
        elif key == "q":
            return None
        elif key == "backspace" and current_path != Path(start_path):
            current_path = current_path.parent
            selected_idx = 0
            scroll_offset = 0
