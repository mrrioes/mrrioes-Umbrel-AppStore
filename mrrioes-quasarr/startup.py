"""Enable authenticated first-run setup without rotating existing API keys."""
from importlib.metadata import version
from secrets import token_hex


def with_setup_key(onboarding, config_class):
    def run_onboarding(*args, **kwargs):
        config = config_class("API")
        if not config.get("key"):
            config.save("key", token_hex(32))
        return onboarding(*args, **kwargs)
    return run_onboarding


def main():
    import quasarr

    if version("quasarr") == "6.1.6":
        from quasarr.storage.config import Config
        # Quasarr has already initialized the configuration paths by this point.
        quasarr.hostnames_config = with_setup_key(quasarr.hostnames_config, Config)
    quasarr.run()


if __name__ == "__main__":
    main()
