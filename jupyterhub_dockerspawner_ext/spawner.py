# SPDX-FileCopyrightText: 2023 tobias haubold
# SPDX-License-Identifier: BSD-3-Clause
"""Provides extensions and customizations for the jupyterhub docker spawner."""
import datetime
import typing

import traitlets
import dockerspawner


class DefaultUrlProvider:
    """Callable that is able to modify the `default_url` of the jupyter user server to start in a docker container,
    depending on the docker image that was chosen by the user."""
    def __call__( self, spawner ) -> None:
        assert spawner is not None, "spawner is None!"
        assert spawner.image is not None, "spawner.image is None!"
        # default: return the configuration setting of the spawner
        return spawner.default_url


class DefaultEnvModifier:
    """Callable that is able to modify the environment variables for the user server to spawn."""
    def __call__( self, env: dict[ str, typing.Any ], spawner ) -> dict[ str, typing.Any ]:
        return env


class DefaultCommandModifier:
    """Callable that is able to modify the command and arguments to start the jupyter user server in a docker container."""
    def __call__( self, command: traitlets.List, spawner ) -> traitlets.List:
        """Returns the command with arguments to start the user server in a docker container.

        The spawner is assumed to be a `DockerSpawner` and provides access to the docker image on
        `spawner.image` and the user on `spawner.user.name` for whom the container is started.

        Args:
            command: the command with arguments represented as a list of strings
            spawner: the spawner instance that is used to start the jupyter server for a user

        Returns:
            the command and arguments to start the user server represented as a list of strings
        """
        assert spawner is not None, "spawner is None!"
        assert spawner.image is not None, "spawner.image is None!"

        # default: return the command unchanged
        return command


class DefaultArgsModiifer:
    """No-op implementation. The arguments could be modified by the `CommandModifier` for simplicity too."""
    def __call__( self, args: list[str], spawner ) -> list[str]:
        """Returns the given `args` unmodified."""
        return args


class DefaultVolumesModifier:
    """Callable that is able to modify the volumes that are bind mounted into the container running the user server."""
    def __call__( self, volumes: dict[str, dict[str, str]], spawner ) -> dict[str, dict[str, str]]:
        """Returns the volumes that are bind mounted into the container.

        The spawner is assumed to be a `DockerSpawner` and provides access to the docker image on
        `spawner.image` and the user on `spawner.user.name` for whom the container is started.

        The `volumes` are represented in the form: `{ '/host/dir': { 'bind': '/guest/dir', 'mode': 'rw' } }`.
        The `mode` could be `rw` for read and write access or `ro` for read only.

        Args:
            volumes: the volumes that are bind mounted into the container represented as a dict of dicts
            spawner: the spawner instance that is used to start the jupyter server for a user

        Returns:
            the volumes that are bind mounted into the container represented as a dict of dicts
        """
        assert spawner is not None, "spawner is None!"
        assert spawner.image is not None, "spawner.image is None!"
        assert spawner.user is not None, "spawner.user is None!"

        # default: return the volumes unchanged
        return volumes


class DockerSpawner( dockerspawner.dockerspawner.DockerSpawner ):
    """Provides extensions to the jupyterhub `DockerSpawner` to provide backward compatibility to start user servers 
    in docker images having jupyterhub versions 1 or 2 installed or where users work in different directories."""

    url_provider = traitlets.Callable(
        default_value = DefaultUrlProvider(),
        config = True,
        help = """Callable with the argument `spawner` that return the `default_url` the spawner should use to start the user server."""
    )

    env_modifier = traitlets.Callable(
        default_value = DefaultEnvModifier(),
        config = True,
        help = """Callable with the arguments `spawner` and `default_url_provider` that modifies the environment variables 
        for the user server to start in docker container.
        """
    )

    command_modifier = traitlets.Callable(
        default_value = DefaultCommandModifier(),
        config = True,
        help = """
        Callable with the arguments `cmd`, `spawner` and `default_url_provider` that modifies the command to start the user server in the docker container.
        The callable should return a list of strings.
        """
    )

    args_modifier = traitlets.Callable(
        default_value = DefaultArgsModiifer(),
        config = True,
        help = """
        Callable with the arguments `args` and `spawner` that modifies the arguments of the docker container command.
        The callable should return a list of strings.
        """
    )

    volumes_modifier = traitlets.Callable(
        default_value = DefaultVolumesModifier(),
        config = True,
        help = """
        Callable with the arguments `volumes` and `spawner` that modifies the volumes to be mounted in the docker container.
        The callable should return a dict of dicts in the form: `{'/host/dir': {'bind': '/guest/dir': 'mode': 'rw'}}`.
        """
    )

    server_max_age = traitlets.Int(
        default_value = None,
        allow_none = True,
        config = True,
        help = """
        An integer with the number of seconds of the maximum time the user server will run.
        Ensure to sync it with the command line arguments of the `idle-culler` service, see
        https://github.com/jupyterhub/jupyterhub-idle-culler.
        """
    )


    def get_env(self):
        result = super().get_env()
        result = self.env_modifier( result, self )
        return result

    async def get_command( self ):
        result = await super().get_command()
        result = self.command_modifier( result, self )
        return result

    def get_args( self ):
        result = super().get_args()
        result = self.args_modifier( result, self )
        return result

    def _volumes_to_binds( self, volumes, binds, mode='rw' ) -> dict[str, dict[str, str]]:
        result = super()._volumes_to_binds( volumes, binds, mode )
        result = self.volumes_modifier( result, self )
        return result

    async def start( self ):
        self._verify_user_image()
        self._set_server_timer_envs()
        return await super().start()

    def _verify_user_image( self ):
        """Checks if the image the user used the last time exists, if not, it is removed.

        The docker spawner prioritizes the user chosen option over the `image` attribute value from the config
        that is usually fine, but the user chosen option is persisted to the database.
        If, for any circumstances, the available images change and there is only one image remaining, the options form is
        not shown and dockerspawner tries to use the former user option that might no longer be available.

        Thus, we check if that option is still available and if, we use it, if not, the `image` value should be used instead
        """
        image_option = self.user_options.get('image')
        if image_option is not None:
            if image_option not in self.allowed_images:
                del self.user_options['image']

    def _set_server_timer_envs( self ):
        """Sets the environment variable `JOB_START_TIME` to the current UTC timestamp, and, if the property `server_max_age`
        is set, the environment variable `JOB_RUN_TIME` is set accordingly in the environment of the spawned user server.

        Note that the original `jupyterlab-server-timer` extension uses a default value for `JOB_RUN_TIME` if it is not set.
        That default is hard coded in the extension code. If you don't want that behavior and would display the time
        the server is already running instead, have a look at the fork.

        - original `jupyterlab-server-timer` extension: https://github.com/isginf/jupyterlab-server-timer — https://pypi.org/project/jupyterlab-server-timer/
        - fork: https://github.com/tobi45/jupyterlab-server-timer
        """
        current_utc_timestamp = int( datetime.datetime.now( datetime.timezone.utc ).timestamp() )
        self.environment['JOB_START_TIME'] = current_utc_timestamp
        if self.server_max_age is not None:
            # note: negative values are ignored and if not set the original extension uses a default value instead
            self.environment['JOB_RUN_TIME'] = self.server_max_age
