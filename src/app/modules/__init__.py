"""Business domain modules (vertical slices). Each module is internally layered:

``api/`` → ``application/`` → ``domain/``, with ``infrastructure/`` implementing
its own repository ports. Cross-module imports are allowed within the app.
"""
