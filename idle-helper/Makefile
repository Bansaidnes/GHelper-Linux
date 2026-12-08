# vendored from wayland-protocols (staging/ext-idle-notify, MIT), so older distros without it can build
XML = ext-idle-notify-v1.xml
ghelper-idle: ghelper-idle.c ext-idle-notify-v1-protocol.c ext-idle-notify-v1-client-protocol.h
	$(CC) -O2 -Wall -o $@ ghelper-idle.c ext-idle-notify-v1-protocol.c $(shell pkg-config --cflags --libs wayland-client)
ext-idle-notify-v1-client-protocol.h:
	wayland-scanner client-header $(XML) $@
ext-idle-notify-v1-protocol.c:
	wayland-scanner private-code $(XML) $@
clean:
	rm -f ghelper-idle ext-idle-notify-v1-*
