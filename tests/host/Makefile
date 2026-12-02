# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
CC = gcc
CPPFLAGS += -I../../src/core -I../../include
CFLAGS += -std=c11 -Wall -Wextra -Werror
OUT = ../../build/host
HDRS = $(wildcard ../../src/core/*.h ../../include/*.h)

.PHONY: all test t1
all: $(OUT)/test_foundation $(OUT)/test_baum

$(OUT)/test_foundation: test_foundation.c ../../src/core/baum.c $(HDRS)
	mkdir -p $(OUT)
	$(CC) $(CPPFLAGS) $(CFLAGS) test_foundation.c ../../src/core/baum.c -o $@

$(OUT)/test_baum: test_baum.c ../../src/core/baum.c $(HDRS)
	mkdir -p $(OUT)
	$(CC) $(CPPFLAGS) $(CFLAGS) test_baum.c ../../src/core/baum.c -o $@

t1: $(OUT)/test_baum
	$(OUT)/test_baum

test: all
	$(OUT)/test_foundation
	$(OUT)/test_baum