# vendored from wlr-protocols (unstable/wlr-gamma-control-unstable-v1, MIT)
XML = wlr-gamma-control-unstable-v1.xml
ghelper-gamma: ghelper-gamma.c wlr-gamma-control-unstable-v1-protocol.c wlr-gamma-control-unstable-v1-client-protocol.h
	$(CC) -O2 -Wall -o $@ ghelper-gamma.c wlr-gamma-control-unstable-v1-protocol.c $(shell pkg-config --cflags --libs wayland-client) -lm
wlr-gamma-control-unstable-v1-client-protocol.h:
	wayland-scanner client-header $(XML) $@
wlr-gamma-control-unstable-v1-protocol.c:
	wayland-scanner private-code $(XML) $@
clean:
	rm -f ghelper-gamma wlr-gamma-control-unstable-v1-*
