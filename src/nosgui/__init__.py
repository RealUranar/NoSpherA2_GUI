def main() -> None:
    import sys
    if "--doctor" in sys.argv[1:]:
        from nosgui.debug import doctor
        sys.exit(doctor())
    if "--mcp" in sys.argv[1:]:
        from nosgui.mcp import serve
        sys.exit(serve())
    from nosgui.main import run
    run()
