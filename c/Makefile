# AXL C core — plain Makefile (GNU make). CMake is also provided for MSVC/IDEs.
# Usage: make            build static library + tests
#        make test       run tests
#        make CC=aarch64-linux-gnu-gcc   cross build
#        make ASM=1      enable assembly hot paths for the host architecture
CC      ?= cc
AR      ?= ar
CFLAGS  ?= -O2
WARN    := -std=c99 -Wall -Wextra -Wpedantic -Wshadow -Wconversion -Wno-sign-conversion
INC     := -Iinclude -Isrc -Ithird_party/monocypher -Ithird_party/blake2
BUILD   ?= build

SRC  := src/axl_cbor.c src/axl_msg.c src/axl_noise.c src/axl_token.c \
        src/axl_session.c src/axl_crypto.c src/axl_util.c
TP   := third_party/monocypher/monocypher.c third_party/monocypher/monocypher-ed25519.c \
        third_party/blake2/axl_blake2s.c

ARCH := $(shell $(CC) -dumpmachine 2>/dev/null)
ASMSRC :=
ifeq ($(ASM),1)
  ifneq (,$(findstring x86_64,$(ARCH)))
    ASMSRC := asm/x86_64/axl_hot.S
    ASMDEF := -DAXL_ASM -DAXL_ASM_NAME=\"x86_64\"
  endif
  ifneq (,$(findstring aarch64,$(ARCH))$(findstring arm64,$(ARCH)))
    ASMSRC := asm/aarch64/axl_hot.S
    ASMDEF := -DAXL_ASM -DAXL_ASM_NAME=\"aarch64\"
  endif
  ifneq (,$(findstring riscv64,$(ARCH)))
    ASMSRC := asm/riscv64/axl_hot.S
    ASMDEF := -DAXL_ASM -DAXL_ASM_NAME=\"riscv64\"
  endif
  ifneq (,$(findstring arm-none-eabi,$(ARCH)))
    ASMSRC := asm/armv7m/axl_hot.S
    ASMDEF := -DAXL_ASM -DAXL_ASM_NAME=\"armv7m\"
  endif
endif

OBJ := $(SRC:%.c=$(BUILD)/%.o) $(TP:%.c=$(BUILD)/%.o) $(ASMSRC:%.S=$(BUILD)/%.o)

all: $(BUILD)/libaxl.a $(BUILD)/test_axl$(EXE)

$(BUILD)/src/%.o: src/%.c include/axl.h src/axl_internal.h
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) $(WARN) $(ASMDEF) $(INC) -c $< -o $@

$(BUILD)/third_party/%.o: third_party/%.c
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -std=c99 $(INC) -c $< -o $@

$(BUILD)/asm/%.o: asm/%.S
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/libaxl.a: $(OBJ)
	$(AR) rcs $@ $^

$(BUILD)/test_axl$(EXE): tests/test_axl.c tests/vectors.h $(BUILD)/libaxl.a
	$(CC) $(CFLAGS) $(WARN) $(ASMDEF) $(INC) tests/test_axl.c $(BUILD)/libaxl.a -o $@ $(LDLIBS)

$(BUILD)/bench$(EXE): bench/bench.c $(BUILD)/libaxl.a
	$(CC) $(CFLAGS) $(ASMDEF) $(INC) bench/bench.c $(BUILD)/libaxl.a -o $@ $(LDLIBS)

# shared library for the Python differential tests (ctypes)
$(BUILD)/libaxl.so: $(SRC) $(TP) $(ASMSRC)
	@mkdir -p $(BUILD)
	$(CC) $(CFLAGS) -fPIC -shared $(ASMDEF) $(INC) $^ -o $@

# Fortran binding test (gfortran or any Fortran 2008 compiler)
ifeq ($(origin FC),default)
  FC := gfortran   # make's built-in default is f77
endif
$(BUILD)/test_axl_f$(EXE): fortran/axl.f90 fortran/test_axl.f90 $(BUILD)/libaxl.a
	@mkdir -p $(BUILD)/fmod
	$(FC) -std=f2008 -Wall -O2 -J$(BUILD)/fmod fortran/axl.f90 fortran/test_axl.f90 $(BUILD)/libaxl.a -o $@ $(LDLIBS)

fortran: $(BUILD)/test_axl_f$(EXE)
	$(RUN) $(BUILD)/test_axl_f$(EXE)

test: $(BUILD)/test_axl$(EXE)
	$(RUN) $(BUILD)/test_axl$(EXE)

bench: $(BUILD)/bench$(EXE)
	$(RUN) $(BUILD)/bench$(EXE)

clean:
	rm -rf $(BUILD)

.PHONY: all test bench fortran clean

$(BUILD)/nano_lamp$(EXE): examples/nano_lamp.c $(BUILD)/libaxl.a
	$(CC) $(CFLAGS) $(WARN) $(INC) examples/nano_lamp.c $(BUILD)/libaxl.a -o $@ $(LDLIBS)

example: $(BUILD)/nano_lamp$(EXE)
	$(RUN) $(BUILD)/nano_lamp$(EXE)
.PHONY: example

# ggwave modem for the sound binding (python/axl/sound.py, SPEC 7 and 8). C++11; not part of the
# C99 core and not linked into it. On Windows (MinGW): make sound SOUNDLIB=build/ggwave.dll
CXX ?= c++
SOEXT := so
ifeq ($(shell uname -s 2>/dev/null),Darwin)
  SOEXT := dylib
endif
SOUNDLIB ?= $(BUILD)/libggwave.$(SOEXT)
$(SOUNDLIB): third_party/ggwave/ggwave.cpp third_party/ggwave/ggwave/ggwave.h
	@mkdir -p $(dir $@)
	$(CXX) -O2 -std=c++11 -fPIC -shared -Ithird_party/ggwave third_party/ggwave/ggwave.cpp -o $@
sound: $(SOUNDLIB)
.PHONY: sound

# libFuzzer targets (clang only): make fuzz CC=clang; then e.g. build-fuzz/fuzz_msg fuzz/corpus/msg
FUZZ_TARGETS := cbor msg token token_signed noise roundtrip issue
FUZZ_FLAGS := -g -O1 -fsanitize=fuzzer,address,undefined -fno-sanitize-recover=undefined
fuzz: $(FUZZ_TARGETS:%=build-fuzz/fuzz_%)
build-fuzz/fuzz_%: fuzz/fuzz_%.c $(SRC) $(TP) include/axl.h src/axl_internal.h
	@mkdir -p build-fuzz
	$(CC) $(FUZZ_FLAGS) $(INC) $< $(SRC) $(TP) -o $@
.PHONY: fuzz

# Replay-window model check for several window sizes (audit round 2)
window-model:
	@mkdir -p $(BUILD)
	@for w in 64 72 200 1000 2048 4096; do \
	  $(CC) $(CFLAGS) -std=c99 -DAXL_REPLAY_WINDOW=$$w $(INC) tests/test_window_model.c $(SRC) $(TP) -o $(BUILD)/window_model_$$w$(EXE) $(LDLIBS) && \
	  $(BUILD)/window_model_$$w$(EXE) || exit 1; done
.PHONY: window-model
