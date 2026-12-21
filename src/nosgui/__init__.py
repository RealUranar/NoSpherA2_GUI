def main() -> None:
    import sys
    if "--doctor" in sys.argv[1:]:
        from nosgui.debug import doctor
        sys.exit(doctor())
    from nosgui.main import run
    run()
