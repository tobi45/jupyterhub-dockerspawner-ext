# JupyterHub DockerSpawner Extensions

The primary drivers behind these extensions were the following use cases:

1) re-enable backward compatibility for older jupyterhub versions
2) provide available docker images on the host system to be selected by users
3) dynamic configuration changes based on the docker image being started or the current user
4) support for the [`jupyterlab-server-timer`](https://github.com/tobi45/jupyterlab-server-timer) extension


## Re-Enable Backward Compatibility

In a usual JupyterHub setup with `dockerspawner`, the `jupyterhub` is installed twice: it runs the hub web application where all users start their servers and it is installed in each docker image that provides the jupyer environment with the jupyter user server in which each user works.

At some point in time `dockerspawner` dropped support for older `jupyerhub` versions. As this is understandable and reasonable, it is sometimes challenging in research and teaching: reproducing research results, the effort to adapt teaching materials, etc.

The `DockerSpawner.env_modifier` and `DockerSpawner.command_modifier` allow to change how configuration settings are passed to the users docker container.

**Note** — the adjustments below solved the backward compatibility issue for our setup. Your setup is probably different and might need other tweaks.

A sample configuration may look like this:

```python
class EnvModifier( jupyterhub_dockerspawner_ext.spawner.DefaultEnvModifier ):
    def __call__( self, env: dict[ str, typing.Any ], spawner: DockerSpawner ) -> dict[ str, typing.Any ]:
        # backward compatibility for docker images with jupyterhub version 1 and 2
        # the command argument --SingleUserNotebookApp.default_url is ignored and the environment variable JUPYTERHUB_DEFAULT_URL used instead
        _, _, attributions = ImageProvider.parse_image( spawner.image )
        if 'jh1' in attributions or 'jh2' in attributions:
            # note: use the url provider for the correct default url to use with the docker image
            env['JUPYTERHUB_DEFAULT_URL'] = spawner.url_provider( spawner )
        return env

class CommandModifier( jupyterhub_dockerspawner_ext.spawner.DefaultCommandModifier ):
    def __call__( self, command: traitlets.List, spawner: DockerSpawner ) -> traitlets.List:
        result = super().__call__( command, spawner )

        # backward compatibility for docker images with jupyterhub versions 1 and 2
        # set the command including arguments
        _, _, attributions = ImageProvider.parse_image( spawner.image )
        if 'jh1' in attributions or 'jh2' in attributions:
            # note: jupyterlab version 3 ignores --SingleUserNotebookApp.default_url and uses the environment variable 
            #       JUPYTERHUB_DEFAULT_URL
            # note: use the url provider for the correct default url to use with the docker image
            url = spawner.url_provider( spawner )
            result = ['jupyterhub-singleuser'] + [ '--ip=0.0.0.0', f'--SingleUserNotebookApp.default_url={url}' ]

        return result

c.JupyterHub.spawner_class = 'jupyterhub_dockerspawner_ext.spawner.DockerSpawner'
c.DockerSpawner.env_modifier = EnvModifier()
c.DockerSpawner.command_modifier = CommandModifier()
```


## Provide Available Docker Images

Although the `DockerSpawner.allowed_images` can be configured with a `callable`, its use is limited because the `DockerSpawner.options_form` default value evaluates the `allowed_images` during startup. Thus we provide the classes `SpawnerOptionsForm` and `ImageProvider` to reflect changes in the available docker images directly in the web interface without restarting the hub.

The main driver behind is the use of a continuous integration and delivery system (CI/CD) that builds docker images with jupyter environments and deploys them on our servers. Thus we avoid configuration changes and the need to restart the hub.

A sample configuration may look like this:

```python
# provide users the docker images available on the host matching those specifications
image_provider = jupyterhub_dockerspawner_ext.provider.ImageProvider(
    filter_prefix = '',   # e. g. the domain name of the local docker registry
    # note: if a docker image doesn't have any listed attribution in its name, it is not shown
    attribution_order = ['jh4', 'jh2', 'jh1', 'deprecated'],
    attribution_hide = [ 'test' ]
)

# specify a callable to allow the html form to adjust to the currently available images on the host
widget = 'select'   # choices: select, button, radio, test
c.DockerSpawner.options_form = jupyterhub_dockerspawner_ext.spawner.SpawnerOptionsForm( image_provider, widget )
c.DockerSpawner.allowed_images = {}

# note: in addition to `allowed_images`, the `SpawnerOptionsForm` sets the `image` to the first docker image found
# note: when `allowed_images` contains only 1 entry, docker spawner ignores that entry and uses `image`
#       which default to the image `jupyterhub-singleuser`
c.DockerSpawner.image = 'tensorflow:latest'   # just to be safe in case the machinery fails, or set to empty string ''
```


## Dynamic Configuration

The docker images with the jupyter environment for our users evolved over time. The `DockerSpawner.url_provider` allows to change the `default_url` that is opened when the user server starts and the `DockerSpawner.volumes_modifier` allows to reconfigure bind mounts.

The `spawner` provides access to the docker image on `spawner.image` a container is started from and the user on `spawner.user.name` for whom the container ist started.

A sample configuration might look like this:

```python
class UrlProvider( jupyterhub_dockerspawner_ext.spawner.DefaultUrlProvider ):
    def __call__( self, spawner ) -> None:
        default_url = super().__call__( spawner )
        _, _, attributions = ImageProvider.parse_image( spawner.image )
        # open the intro notebook if a flag is present in the docker image tag
        if 'flag' in attributions:
            default_url = '/lab/tree/data/intro.ipynb'
        return default_url

class SpecialVolumesModifier( jupyterhub_dockerspawner_ext.spawner.DefaultVolumesModifier ):
    def __call__( self, volumes: dict[ str, dict[ str, str ] ], spawner: DockerSpawner ) -> dict[ str, dict[ str, str ] ]:
        result = super().__call__( volumes, spawner )

        # sample: additional bind mount for a subset of users
        if spawner.user.name == 'pinky':
            result |= { '/tmp': { 'bind': '/host_tmp', 'mode': 'ro' } }

        # sample: change mount paths inside container
        _, _, attributions = ImageProvider.parse_image( spawner.image )
        if 'flag' in attributions:
            # replace the `bind` value in the dict: `{'/host/dir': {'bind': '/guest/dir': 'mode': 'rw'}}`
            def map_bind( host_dir: str, mapping: dict[ str, str ] ):
                if host_dir == '/host/dir':
                    mapping[ 'bind' ] = '/tmp'
                return mapping
            result = { host_dir: map_bind( host_dir, mapping ) for host_dir, mapping in result.items() }
        return result

c.JupyterHub.spawner_class = 'jupyterhub_dockerspawner_ext.spawner.DockerSpawner'
c.DockerSpawner.url_provider = UrlProvider()
c.DockerSpawner.volumes_modifier = SpecialVolumesModifier()
```


## Support for `jupyterlab-server-timer`

Although you could set both environment variables using a `DockerSpawner.env_modifier`, you can simply set `DockerSpawner.server_max_age` to the maximal duration in minutes a user server runs before it is culled. See: https://github.com/tobi45/jupyterlab-server-timer

A sample configuration might look like this:

```python
# limit the runtime of user servers, see: https://github.com/jupyterhub/jupyterhub-idle-culler
c.JupyterHub.load_roles = [ {
    # note: 'admin:users' only needed to cull users
    'name': 'idle-cull-permissions',
    'scopes': [ 'list:users', 'read:users:activity', 'read:servers', 'delete:servers' ],
    'services': [ 'idle-cull-service' ]
} ]

# »» cull user servers after a max age
user_server_max_age = 6000   # in seconds
c.JupyterHub.services = [ {
    'name': 'idle-cull-service',
    'command': [ sys.executable, '-m', 'jupyterhub_idle_culler', f'--max-age={user_server_max_age}' ]
} ]

c.JupyterHub.spawner_class = 'jupyterhub_dockerspawner_ext.spawner.DockerSpawner'
c.DockerSpawner.server_max_age = user_server_max_age
```



## Development

The most important things to get started:

- requires: a python environment with `hatch` and a compatible python version, see `pyproject.toml`
    - https://hatch.pypa.io/latest/ — https://hatch.pypa.io/1.13/cli/reference/
    - note: you can use the `.devcontainer.json` configuration based on the `docker-compose.yaml`, see: https://containers.dev/implementors/json_reference/
- run `hatch run provider` to list the docker images of your host a jupyerhub user could select from
    - note: you can use the command line arguments `--filter-prefix`, `--order` and `--hide`
- run `hatch run hub` to start the sample jupyterhub, see `config/jupyterhub_config.py`
- run `hatch run debug` to start the sample jupyterhub with `debugpy` to debug project sources
    - attach your debugger to the debug process, e. g. the visual studio code `launch.json` entry:
        ```json
        {
            "name": "jupyterhub",
            "type": "debugpy",
            "request": "attach",
            "connect": {
                "host": "localhost",
                "port": 5678
            },
            "justMyCode": false
        }
        ```
- note: the `dockerfile` contains a `builder` and a `service` target with which you can build a docker image


## Funding

The work was conducted as part of the research project **KI-StudiUm** at the [**Westsächsische Hochschule Zwickau**](https://www.whz.de/english/), which was funded by the [**Federal Ministry of Research, Technology and Space**](https://www.bmftr.bund.de/EN/Home/home_node.html) as part of the federal-state initiative "KI in der Hochschulbildung" under the funding code `16DHBKI063`.

<picture>
    <source srcset="assets/bmftr-en-dark.svg" media="(prefers-color-scheme: dark)">
    <img src="assets/bmftr-en-light.svg" height="75px">
</picture>
<picture>
    <source srcset="assets/whz-en-dark.svg" media="(prefers-color-scheme: dark)">
    <img src="assets/whz-en-light.svg" height="75px">
</picture>
