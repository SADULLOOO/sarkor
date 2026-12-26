def public_name(user) -> str:
    """Name for guests: "Rahimov Yusuf" -> "Rahimov Y."."""
    parts = user.name.split()
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]} {parts[1][0]}."
