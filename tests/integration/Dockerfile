ARG BASE
FROM ${BASE}
# Docker images forbid packages to start their services; no real server does.
RUN apt-get update -qq \
	&& DEBIAN_FRONTEND=noninteractive apt-get install -yqq systemd systemd-sysv dbus openssh-server sudo iproute2 \
	&& apt-get clean \
	&& rm -f /usr/sbin/policy-rc.d \
	&& useradd -m cloud \
	&& echo 'cloud ALL=(ALL) NOPASSWD:ALL' >/etc/sudoers.d/90-cloud-init-users \
	&& printf 'PermitRootLogin yes\nPasswordAuthentication yes\n' >/etc/ssh/sshd_config.d/50-cloud-init.conf
STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
