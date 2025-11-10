# SPDX-FileCopyrightText: 2023 tobias haubold
# SPDX-License-Identifier: BSD-3-Clause
"""Provides the class `ImageProvider` that can be configured as `DockerSpawner.allowed_image` and displays a list of 
docker images currently available on the system."""
import dataclasses
import datetime
import re
import traceback
import typing

import docker
import docker.models.images
import dateutil.parser


@dataclasses.dataclass
class Image:
    """Represents a docker image with a jupyter server environment a user is able to choose to work with."""
    name: str
    attributions: list[ str ]
    created: datetime.datetime
    bucket: str
    tag: str

    def display_name( self, name_attribution_separator: str = ' :  ', attribution_separator: str = '  ', attribution_date_separator: str = '  ' ) -> str:
        # replace '-' by blank ' '
        result = self.name.replace( '-', ' ' )
        attribution = self.attribution_str( attribution_separator, ' ' )
        # append attribution separator
        if len( result ) > 0 and len( attribution ) > 0:
            result += name_attribution_separator
        # append attributions
        result += attribution
        # append date
        if self.created is not None:
            result += attribution_date_separator
            result += self.created_str()
        return result

    def created_str( self ) -> str:
        return self.created.strftime( '%Y-%m-%d' )

    def attribution_str( self, attribution_separator: str = ' — ', name_version_separator: str = ' ' ) -> str:
        return attribution_separator.join( self.attributions_as_name_version( name_version_separator ) )

    def attributions_as_name_version( self, separator: str = ' ' ) -> list[ str ]:
        pattern = re.compile( '([A-Za-z]+)(\\d+(\\.\\d+)+)?' )
        def format( attribution ) -> str:
            match = pattern.match( attribution )
            if match is not None and match.group( 2 ) is not None:
                return separator.join( match.groups()[ :2 ] )
            return attribution
        return [ format( it ) for it in self.attributions ]


class ImageProvider:
    """Provides a filtered list of the docker images currently available on the system.

    A docker image is usually tagged with a human readable identifier according the pattern `name:tag`. Both name and tag 
    allow the dash character `-` as separator. We refer to the parts of the tag separated by `-` as attributions.

    There are two filter mechanisms: the filter prefix and the attribution order. If a docker image doesn't have any
    attribution listed, it is not displayed.

    Usage:
        Here is a sample configuration, but see `spawner.SpawnerOptionsForm` for implementation specific behavior of
        `dockerspawner.DockerSpawner`.

        ```python
        c.DockerSpawner.allowed_images = jupyterhub_dockerspawner_ext.provider.ImageProvider(
            filter_prefix = '',   # e. g. the domain name of the local docker registry
            attribution_order = ['jh4', 'jh2', 'deprecated'],
            attribution_hide = [ 'test' ] )
        c.DockerSpawner.image = '<default image always available>'
        ```

    Attributes:
        attribution_order: a `list[ str ]` to select images by attributions mentioned in their tags. The order of the attributions 
                                         prescribe the order of the images.
        filter_prefix: an optional string to filter docker images by the prefix of their name and to trim that prefix from
                       the display name
        attribution_hide: an optional list of attributions that are shouldn't appear in the display name
    """
    def __init__( self, filter_prefix: str = '',
                  attribution_order: list[ str ] = None,
                  attribution_hide: list[ str ] = None ):
        self.filter_prefix = '' if filter_prefix is None else filter_prefix
        self.attribution_order = [] if attribution_order is None else attribution_order
        self.attribution_hide = [] if attribution_hide is None else attribution_hide
        self.image_cache = []

    def __call__( self, spawner = None ) -> dict[ str, str ]:
        """Returns a dict of docker images as required by the `DockerSpawner.allowed_images` attribute, i. e. in the form
        `{ 'display name': 'image identifier' }`.

        See: https://jupyterhub-dockerspawner.readthedocs.io/en/latest/api/index.html#dockerspawner.DockerSpawner.allowed_images
        """
        try:
            self.image_cache = self.find()
            self.image_cache.sort( key = lambda x: self.attribution_order.index( x.bucket ) )

        except Exception:
            traceback.print_exc()

        return { image.display_name(): image.tag for image in self.image_cache }

    def find( self ) -> list[ Image ]:
        """Returns a filtered list of image that are available for the user to select."""
        result = []
        prefix_length = len( self.filter_prefix )
        images_all = self.all_images()
        for it in images_all:
            for tag in it.tags:
                if tag.startswith( self.filter_prefix ):
                    # determine image name, image tag, and attributions
                    try:
                        image_name, image_tag, image_attributions = self.__class__.parse_image( tag )
                        # check if image is selected by any attribution
                        bucket_key = self.bucket( image_tag )
                        if bucket_key is None:
                            continue
                        # creation date
                        created_datetime = self.created( it )
                        # name without prefix
                        name = image_name[ prefix_length: ] if len( image_name ) >= prefix_length else image_name
                        # filter attributions
                        attributions = [ it for it in image_attributions if it not in self.attribution_hide ]

                        result.append( Image( name, attributions, created_datetime, bucket_key, tag ) )
                    except Exception:
                        traceback.print_exc()
                        continue
        return result

    def all_images( self ) -> list[ docker.models.images.Image ]:
        """Returns all available docker images on the system."""
        client = docker.from_env()
        return client.images.list()

    def bucket( self, image_tag ) -> typing.Union[ str, None ]:
        """Returns the name of the bucket or `None` in case the image should not be displayed."""
        # for name in reversed( self.selectors ):
        #     selectors = self.selectors[ name ]
        #     if any( True for it in selectors if it in image_tag ):
        #         return name
        # note: images that qualify for multiple attributions the last / lowest should have precedence
        for attribution in reversed( self.attribution_order ):
            if attribution in image_tag:
                return attribution
        # default: the image shouldn't appear
        return None

    @staticmethod
    def created( image: docker.models.images.Image ) -> datetime.datetime:
        """Returns the date the given docker image was created."""
        created_str = image.attrs['Created']
        result = dateutil.parser.isoparse( created_str )
        # result = datetime.datetime.fromisoformat( created_str ) # note: works with python 3.11
        return result

    @staticmethod
    def parse_image( docker_tag: str ) -> tuple[ str, str, list[ str ] ]:
        """Returns the image name, image tag and the list of attributions for the given docker tag."""
        # split docker tag into image name and image tag
        parts: list[ str ] = docker_tag.rsplit( ':' )
        if len( parts ) != 2:
            raise ValueError('Invalid docker tag! The docker tag of an image has the form `name:tag`, e. g. `docker:latest`!')
        name = parts[ 0 ]
        tag = parts[ 1 ]
        attributions: list = tag.split( '-' )
        return name, tag, attributions


class SpawnerOptionsForm:
    """Provides the contents of the HTML form element to select a docker image.

    The `DockerSpawner.options_form` default value is provided by a callable that evaluates the `allowed_images` during startup.
    Thus, setting `DockerSpawner.allowed_images` to a callable has limited benefit as it is only called once during startup.
    To update the list of available docker images the user could choose from, we need to set the `options_form` to a callable.

    Note that `DockerSpawner` accesses `allowed_images` twice when a user tries to start a container: first to display the options
    form (if it is a callable) and a second time in `check_allowed()`. To prevent a `allowed_images` callable to be called twice,
    this objects uses the `ImageProvider` to populate `allowed_images` and if not set `image` too.

    Usage:
        ```python
        image_provider = jupyterhub_dockerspawner_ext.provider.ImageProvider(
            filter_prefix = '',   # e. g. the domain name of the local docker registry
            attribution_order = ['jh4', 'jh2', 'jh1', 'deprecated'],
            attribution_hide = [ 'jh1' ]
        )

        c.DockerSpawner.options_form = jupyterhub_dockerspawner_ext.spawner.SpawnerOptionsForm( image_provider )
        c.DockerSpawner.allowed_images = {}
        c.DockerSpawner.image = ''   # or a default in case the machinery fails
        ```

    Attributes:
        provider: a callable that provides a dict of docker images to choose from, item key is the display name and 
                  item value the docker image according the pattern `name:tag`
    """
    def __init__( self, image_provider: ImageProvider, widget: str = 'select' ):
        # note: this object gets cloned using pickle for each hub user, thus we don't cache the images and
        #       update them using a periodic task
        self.provider = image_provider
        self.widget = widget

    def __call__( self, spawner ) -> str:
        """Returns the contents of an HTML form to select a docker image."""
        # note: the spawner evaluates the selected image by the user in `check_allowed()` that calls `_get_allowed_images()`
        #       that would evaluate the callable `allowed_images`, thus docker images would be retrieved twice for each user
        #       when starting a server.
        # Thats why we set `allowed_images` in the config to an empty dict and populate it here.
        images = self.provider()
        spawner.allowed_images = images

        # set default image to the first image found if not yet set
        if len( images ) > 0 and ( spawner.image is None or len(spawner.image) == 0 ):
            spawner.image = next( iter( images.values() ) )

        # show form only when there are images to choose from
        if len( images ) <= 1:
            return ''

        # pre-select environment: prefer last user image over spawners default image
        default_image = spawner.user_options.get('image') if 'image' in spawner.user_options else spawner.image
        def is_selected( image: Image ) -> bool:
            """Returns `True` if the given image should be pre-selected in the list, otherwise `False`."""
            # print( '» user       ', spawner.user_options.get('image') )
            # print( '» spawner    ', spawner.image )
            # print( '» image tag  ', image.tag )
            # print( '» image value', image.display_name() )
            return image.display_name() == default_image

        # determine widget
        if self.widget == 'button':
            container_fn, option_fn = self._container_html_div,    self._option_html_button
        elif self.widget == 'radio':
            container_fn, option_fn = self._container_html_div,    self._option_html_radio
        else:   # 'select' — the default option
            container_fn, option_fn = self._container_html_select, self._option_html_option

        # note: instead of `images` or `spawner.allowed_images` we use the `Image` objects directly for more structured display
        options = [ option_fn( index, image, is_selected( image ) ) for index, image in enumerate( self.provider.image_cache ) ]
        return container_fn( options )

    def _container_html_select( self, options_html: list[str] ) -> str:
        """Returns the default selection of the environment using an html `select` element."""
        # note: form derived from dockerspawner source that was derived from wrapspawner.ProfileSpawner
        return f'''
        <label for="image">Select the environment to work with:</label>
        <select class="form-control" name="image" required autofocus>
        { "".join( options_html ) }
        </select>
        '''

    def _option_html_option( self, index: int, image: 'Image', is_selected: bool = False ) -> str:
        """Returns the default representation of an environment as an html `option` element."""
        # note: form derived from dockerspawner source that was derived from wrapspawner.ProfileSpawner
        name = image.display_name()
        return f'<option value="{name}" { "selected" if is_selected else "" }>{name}</option>'

    def _container_html_div( self, options_html: list[str] ) -> str:
        """"""
        return f'''
            <div class="d-flex flex-column row-gap-1">
            { "".join( options_html ) }
            </div>
        '''

    def _option_html_radio( self, index: int, image: 'Image', is_selected: bool = False ) -> str:
        """Returns the html code for one option as a `Radio` button."""
        return f'''
            <div class="form-check my-1">
            <input type="radio" class="form-check-input" name="image" id="env-{index}"
                    value="{image.display_name()}" { "checked" if is_selected else "" }>
            <label class="form-check-label text-start d-flex" for="env-{index}">
                { self._name_span( image ) }
                <span class="flex-fill">
                    { ''.join( [
                        f'<span class="border border-primary rounded p-1 me-1">{it}</span>'
                        for it in image.attributions_as_name_version()
                    ] ) }
                </span>
                <span class="">{image.created_str()}</span>
            </label>
            </div>
        '''

    def _option_html_button( self, index: int, image: 'Image', is_selected: bool = False ) -> str:
        """Returns the html code for one option as a `Button`."""
        return f'''
            <input type="radio" class="btn-check" name="image" id="env-{index}" autocomplete="off"
                    value="{image.display_name()}" { "checked" if is_selected else "" }>
            <label class="btn btn-outline-success text-start d-flex" for="env-{index}">
                { self._name_span( image ) }
                <span class="flex-fill">{image.attribution_str()}</span>
                <span class="">{image.created_str()}</span>
            </label>
        '''

    def _name_span( self, image: 'Image' ) -> str:
        """Returns an html `span` element with the name of the given image when needed, or an empty string."""
        if len( image.name.strip() ) == 0:
            return ''
        else:
            return f'<span class="me-3">{image.name}</span>'



# » run when started as script
if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument( '--filter-prefix', help = 'Optional prefix to filer the docker images.' )
    parser.add_argument( '--order', nargs = '*', help = 'Optional list of attributions used to sort docker images.' )
    parser.add_argument( '--hide', nargs = '*', help = 'Optional list of attributions that are not displayed to the user.' )
    args = parser.parse_args()
    image_provider = ImageProvider(
        filter_prefix = args.filter_prefix, attribution_order = args.order, attribution_hide = args.hide
    )
    print( '» docker images found using:', f'--filter-prefix { args.filter_prefix }', f'--order { args.order }', f'--hide { args.hide }' )
    for name, tag in image_provider().items():
        print( ' ', name, '  » ', tag )
