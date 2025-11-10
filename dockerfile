# https://docs.docker.com/reference/dockerfile/
# the image tag of the official jupyterhub docker image, see service stage
ARG TAG
ARG UID=1000
FROM jupyterhub/jupyterhub:$TAG AS base


# development container
# - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
FROM python:3.9 AS devel

# note: add ubuntu user to group 998 / docker to allow permissions to docker socket (e. g. using python client api)
ARG UID
ARG USER=devel

RUN groupadd --gid ${UID} ${USER}   && \
    groupadd --gid 998 docker   && \
    useradd --create-home --shell /bin/bash --groups sudo --gid ${UID} --uid ${UID} ${USER}   && \
    echo "%${USER} ALL=(ALL) NOPASSWD: /usr/bin/apt" >> /etc/sudoers   && \
    usermod --append --groups 998 ${USER}
USER ${USER}

# note: somehow docker doesn't compute sha512 checksum
# ADD --checksum=sha512:774f51ef51821b2896739108f51a91a81abb79f5adbb8dab8629a095ad71443c617cc35350b2a41b86a9179527a43de69e975c6ebec7e8d507a97b21fb4ceb73   \
ADD --chown=${USER}:${USER} --checksum=sha256:2d8359a64a3cb07c02389ad88ceecd43f2fa469c06104f92f98df5b6f315275f   \
    https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh /tmp/nvm-install.sh
SHELL ["/bin/bash", "--login", "-c", "-i"]
RUN bash /tmp/nvm-install.sh   && \
    \. "$HOME/.nvm/nvm.sh"   && \
    nvm install --lts   && \
    corepack enable   && \
    npm install --global configurable-http-proxy@4.x   && \
    pip install --no-cache-dir hatch
SHELL ["/bin/bash", "--login", "-c"]


# builds the python package
# - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
FROM devel AS builder

COPY --chown=${USER}:${USER} . /workspace/
WORKDIR /workspace
RUN hatch build


# builds the production image for deployment
# - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
FROM base AS service

# install cull service + docker spawner + docker spawner extensions
COPY --from=builder /workspace/build/*.whl /srv/
RUN pip install --no-cache-dir   \
        jupyterhub-idle-culler   \
        dockerspawner   \
        /srv/*.whl
