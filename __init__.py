from .adapter import FluxerAdapter, check_fluxer_requirements


def register(ctx):
    ctx.register_platform(
        name="fluxer",
        label="Fluxer",
        adapter_factory=lambda config: FluxerAdapter(config),
        check_fn=check_fluxer_requirements,
        validate_config=lambda config: bool(config.token),
        required_env=["FLUXER_BOT_TOKEN"],
        allowed_users_env="FLUXER_ALLOWED_USERS",
        allow_all_env="FLUXER_ALLOW_ALL_USERS",
        max_message_length=FluxerAdapter.MAX_MESSAGE_LENGTH,
        cron_deliver_env_var="FLUXER_HOME_CHANNEL",
        platform_hint="You are chatting through Fluxer. Keep replies concise and readable in chat.",
    )

__all__ = ["FluxerAdapter", "check_fluxer_requirements", "register"]
