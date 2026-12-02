# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
CC = gcc
CPPFLAGS += -I../../src/core -I../../include
CFLAGS += -std=c11 -Wall -Wextra -Werror
OUT = ../../build/host

.PHONY: all test
all: $(OUT)/test_foundation

$(OUT)/test_foundation: test_foundation.c ../../src/core/baum.c $(wildcard ../../src/core/*.h ../../include/*.h)
	mkdir -p $(OUT)
	$(CC) $(CPPFLAGS) $(CFLAGS) test_foundation.c ../../src/core/baum.c -o $@

test: all
	$(OUT)/test_foundation
