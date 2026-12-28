/* The original ROM on the mGBA emulator, answering the same commands over TCP as the recompiled game with --tcp, so
 * that game.py can play either. Only for tests: built by __init__.py, never part of the game.
 *
 *   console PORT ROM SAVE        SAVE is read and written like a cartridge's
 *   console PORT ROM SAVE ROM2 SAVE2     two consoles with a cable between them: "who":1 asks the second one, and
 *                                "keyinput2" are its buttons, as frames run on both
 *
 * One JSON object a line, as game.py writes it (no spaces). Numbers are decimal. */
#include <mgba/core/config.h>
#include <mgba/core/core.h>
#include <mgba/core/log.h>
#include <mgba/core/serialize.h>
#include <mgba/internal/gba/gba.h>
#include <mgba/internal/gba/io.h>
#include <mgba/internal/gba/serialize.h>
#include <mgba/internal/gba/sio/lockstep.h>
#include <mgba-util/vfs.h>

#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/tcp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

static struct mCore* core;
static mColor* video;
static unsigned width, height;

/* The game reads some addresses where nothing is. The console then answers with whatever was on its lines last, and that is
 * a chance sample of the sound when its DMA came right before. Counted, as no two runs agree there. */
static int chances;

static void quiet(struct mLogger* l, int category, enum mLogLevel level, const char* format, va_list args) {
	(void) l; (void) category;
	if (!strncmp(format, "Bad memory Load", 15)) {
		struct GBA* gba = core->board;
		chances += gba->cpu->gprs[ARM_PC] - gba->dmaPC == (gba->cpu->executionMode == MODE_THUMB ? WORD_SIZE_THUMB : WORD_SIZE_ARM);
	}
	if (level & (mLOG_FATAL)) {
		vfprintf(stderr, format, args);
		fputc('\n', stderr);
	}
}

static struct mLogger logger = { .log = quiet };

static long number(const char* line, const char* key, long otherwise) {
	char name[40];
	snprintf(name, sizeof(name), "\"%s\":", key);
	const char* at = strstr(line, name);
	return at ? strtol(at + strlen(name), 0, 10) : otherwise;
}

/* Two consoles on one cable. The emulator says which of them has to wait for the other; the one that need not goes on, a few
 * instructions at a time, in this one thread. */
static struct Side {
	struct mLockstepUser user;
	struct GBASIOLockstepDriver driver;
	struct mCore* core;
	mColor* video;
	int asleep;
} sides[2];
static struct GBASIOLockstepCoordinator cable;
static int linked;

static void fall_asleep(struct mLockstepUser* user) {
	((struct Side*) user)->asleep = 1;
}

static void wake_up(struct mLockstepUser* user) {
	((struct Side*) user)->asleep = 0;
}

static int wanted_place(struct mLockstepUser* user) {
	return (struct Side*) user - sides;
}

/* Until both have drawn n more pictures. False when each waits for the other. */
static int frames_together(long n) {
	uint32_t end[2] = { sides[0].core->frameCounter(sides[0].core) + n, sides[1].core->frameCounter(sides[1].core) + n };
	for (;;) {
		int open = 0, moved = 0;
		for (int i = 0; i < 2; ++i) {
			struct mCore* c = sides[i].core;
			open |= (int32_t) (end[i] - c->frameCounter(c)) > 0;
		}
		if (!open) {
			return 1;
		}
		for (int i = 0; i < 2; ++i) {
			for (int k = 0; k < 64 && !sides[i].asleep; ++k, moved = 1) {
				sides[i].core->step(sides[i].core);
			}
		}
		if (!moved) {
			return 0;
		}
	}
}

static int text(const char* line, const char* key, char* out, size_t room) {
	char name[40];
	snprintf(name, sizeof(name), "\"%s\":\"", key);
	const char* at = strstr(line, name);
	if (!at) {
		return 0;
	}
	at += strlen(name);
	size_t n = 0;
	while (*at && *at != '"' && n + 1 < room) {
		if (*at == '\\' && at[1]) {
			++at;
		}
		out[n++] = *at++;
	}
	out[n] = 0;
	return 1;
}

static void hex(FILE* f, const uint8_t* p, size_t n) {
	static const char digits[] = "0123456789abcdef";
	for (size_t i = 0; i < n; ++i) {
		fputc(digits[p[i] >> 4], f);
		fputc(digits[p[i] & 15], f);
	}
}

static uint64_t fnv(const uint8_t* p, size_t n) {
	uint64_t h = 0xcbf29ce484222325ull;
	for (size_t i = 0; i < n; ++i) {
		h = (h ^ p[i]) * 0x100000001b3ull;
	}
	return h;
}

/* The emulator's states leave out where a repeating DMA starts over, which the registers still say. Without it, the
 * per-line effect of a world map writes over whatever registers follow. */
static int load(const void* b) {
	struct GBA* gba = core->board;
	if (!core->loadState(core, b)) {
		return 0;
	}
	for (int i = 0; i < 4; ++i) {
		const uint16_t* r = &gba->memory.io[GBA_REG(DMA0SAD_LO) + 6 * i];
		gba->memory.dma[i].source = (r[0] | (uint32_t) r[1] << 16) & (i ? 0x0FFFFFFF : 0x07FFFFFF);
		gba->memory.dma[i].dest = (r[2] | (uint32_t) r[3] << 16) & (i == 3 ? 0x0FFFFFFF : 0x07FFFFFF);
	}
	return 1;
}

static int state(const char* path, int save) {
	struct VFile* vf = VFileOpen(path, save ? O_CREAT | O_TRUNC | O_RDWR : O_RDONLY);
	if (!vf) {
		return 0;
	}
	size_t n = core->stateSize(core);                   /* plain, so that a test can find and change the work RAM in it */
	void* b = calloc(1, n);
	int ok = save ? core->saveState(core, b) && vf->write(vf, b, n) == (ssize_t) n
	              : vf->read(vf, b, n) == (ssize_t) n && load(b);
	free(b);
	vf->close(vf);
	return ok;
}

static int answering(const struct ARMCore* cpu) {
	return cpu->cpsr.i || cpu->cpsr.priv == MODE_IRQ || cpu->cpsr.priv == MODE_SUPERVISOR || cpu->gprs[ARM_PC] < 0x02000000
	    || cpu->bankedRegisters[BANK_IRQ][0] != 0x03007FA0;     /* the game's routine runs in System mode, with this stack in use */
}

/* One frame, up to where the recompiled game stops too: the picture is drawn, the game's VBlank routine has run, and
 * what it interrupted is about to go on. */
static void frame(void) {
	struct ARMCore* cpu = core->cpu;
	core->runFrame(core);
	for (int i = 0; i < 200 && !answering(cpu); ++i) {
		core->step(core);                               /* the interrupt comes a moment after the last line */
	}
	for (int i = 0; i < 300000 && answering(cpu); ++i) {
		core->step(core);
	}
}

static uint32_t word(const uint8_t* p) {
	return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t) p[3] << 24;
}

static const uint8_t* section(const uint8_t* b, size_t n, const char* tag, size_t least) {
	size_t at = 52;                                     /* magic, version, SHA-1 of the ROM, count */
	while (at + 8 <= n) {
		size_t size = word(b + at + 4);
		if (size > n - at - 8) {
			return 0;
		}
		if (!memcmp(b + at, tag, 4)) {
			return size >= least ? b + at + 8 : 0;
		}
		at += 8 + size;
	}
	return 0;
}

/* Goes on from a savestate of the recompiled game (engine/src/debug/snapshot.cpp): the same memory, registers and
 * processor, on the emulator's own clock. Both stop at the same place of a frame (see frame()), so that clock is right.
 * What sound the emulator has in its queues stays its own. Returns what is wrong, or nothing. */
static const char* adopt(const char* path) {
	struct GBA* gba = core->board;
	struct VFile* vf = VFileOpen(path, O_RDONLY);
	if (!vf) {
		return "no such file";
	}
	size_t n = vf->size(vf);
	uint8_t* b = malloc(n);
	vf->read(vf, b, n);
	vf->close(vf);
	const uint8_t *cpu = section(b, n, "CPU0", 184), *bus = section(b, n, "BUS0", 0x40000 + 0x8000 + 0x400 + 0x18000 + 0x400),
	              *io = section(b, n, "IO_0", 0x400 + 9 + 64 + 24 + 48);
	const char* wrong = 0;
	struct GBASerializedState* s = calloc(1, core->stateSize(core));
	if (!cpu || !bus || !io) {
		wrong = "not a savestate of the recompiled game";
	} else if (word(cpu + 60) < 0x02000000) {
		wrong = "inside the BIOS";
	} else {
		core->saveState(core, s);
		uint32_t cpsr = word(cpu + 64);
		int thumb = cpsr >> 5 & 1, mode = cpsr & 31;
		for (int i = 0; i < 16; ++i) {
			s->cpu.gprs[i] = word(cpu + 4 * i);
		}
		s->cpu.gprs[15] += thumb ? 2 : 4;               /* the emulator counts what it has fetched ahead */
		s->cpuPrefetch[0] = s->cpuPrefetch[1] = 0;      /* fetched again */
		s->cpu.cpsr.packed = cpsr;
		int bank = mode == 0x11 ? 1 : mode == 0x12 ? 2 : mode == 0x13 ? 3 : mode == 0x17 ? 4 : mode == 0x1B ? 5 : 0;
		for (int i = 0; i < 6; ++i) {
			s->cpu.bankedRegisters[i][0] = word(cpu + 68 + 4 * i);
			s->cpu.bankedRegisters[i][1] = word(cpu + 92 + 4 * i);
			s->cpu.bankedSPSRs[i] = word(cpu + 116 + 4 * i);
		}
		for (int i = 0; i < 5; ++i) {
			s->cpu.bankedRegisters[0][2 + i] = word(cpu + 140 + 4 * i);
			s->cpu.bankedRegisters[1][2 + i] = word(cpu + 160 + 4 * i);
		}
		s->cpu.spsr.packed = s->cpu.bankedSPSRs[bank];
		memcpy(s->wram, bus, 0x40000);
		memcpy(s->iwram, bus + 0x40000, 0x8000);
		memcpy(s->pram, bus + 0x48000, 0x400);
		memcpy(s->vram, bus + 0x48400, 0x18000);
		memcpy(s->oam, bus + 0x60400, 0x400);
		uint16_t dispstat = s->io[GBA_REG(DISPSTAT)], vcount = s->io[GBA_REG(VCOUNT)];
		for (int i = 0; i < 0x208 / 2; ++i) {
			int a = 2 * i;
			/* The timers and the sound's control stay with the emulator's own running sound. */
			if ((a >= 0x100 && a < 0x110) || (a >= 0xA0 && a < 0xA8)) {
				continue;
			}
			s->io[i] = io[a] | io[a + 1] << 8;
		}
		s->io[GBA_REG(DISPSTAT)] = (s->io[GBA_REG(DISPSTAT)] & ~7) | (dispstat & 7);
		s->io[GBA_REG(VCOUNT)] = vcount;
		s->io[GBA_REG(IME)] = io[0x208];
		const uint8_t* next = io + 0x400 + 1 + 8 + 64 + 24 + 16;
		for (int i = 0; i < 4; ++i) {
			s->dma[i].nextSource = word(next + 4 * i);
			s->dma[i].nextDest = word(next + 16 + 4 * i);
			s->dma[i].nextCount = 0;                    /* none is under way between two frames */
			s->dmaCountLatch[i] = s->io[GBA_REG(DMA0CNT_LO) + 6 * i];
		}
		s->miscFlags = GBASerializedMiscFlagsClearIrqPending(GBASerializedMiscFlagsClearBlocked(s->miscFlags));
		s->miscFlags = GBASerializedMiscFlagsSetHalted(s->miscFlags, io[0x400]);
		s->biosStall = 0;
		if (s->io[GBA_REG(IE)] & s->io[GBA_REG(IF)]) {
			s->miscFlags = GBASerializedMiscFlagsFillIrqPending(s->miscFlags);
			s->nextIrq = 0;
		}
		if (!load(s)) {
			wrong = "the emulator does not take it";
		}
	}
	free(s);
	free(b);
	return wrong;
}

static void answer(FILE* f, const char* line) {
	if (linked) {
		struct Side* side = &sides[number(line, "who", 0) == 1];
		core = side->core;
		video = side->video;
	}
	struct GBA* gba = core->board;
	struct { const char* name; const uint8_t* at; size_t size; } areas[] = {
		{ "read_ewram", (uint8_t*) gba->memory.wram, 0x40000 },
		{ "read_iwram", (uint8_t*) gba->memory.iwram, 0x8000 },
		{ "read_pal", (uint8_t*) gba->video.palette, 0x400 },
		{ "read_vram", (uint8_t*) gba->video.vram, 0x18000 },
		{ "read_oam", (uint8_t*) gba->video.oam.raw, 0x400 },
	};
	char cmd[40] = "", path[4096];
	text(line, "cmd", cmd, sizeof(cmd));
	if (linked && !strcmp(cmd, "run_frames")) {
		sides[0].core->setKeys(sides[0].core, 0x3FF & ~number(line, "keyinput", 0x3FF));
		sides[1].core->setKeys(sides[1].core, 0x3FF & ~number(line, "keyinput2", 0x3FF));
		fputs(frames_together(number(line, "n", 1)) ? "{\"ok\":true}\n" : "{\"ok\":false,\"error\":\"both wait\"}\n", f);
	} else if (!strcmp(cmd, "run_frames")) {
		long n = number(line, "n", 1);
		core->setKeys(core, 0x3FF & ~number(line, "keyinput", 0x3FF));
		while (n-- > 0) {
			frame();
		}
		fprintf(f, "{\"ok\":true,\"frame\":%u,\"chances\":%i}\n", core->frameCounter(core), chances);
		chances = 0;
	} else if (!strcmp(cmd, "watch")) {                     /* one frame: every instruction that changes the word at addr */
		uint32_t at = number(line, "addr", 0x02000000), old = core->rawRead32(core, at, -1), now, pc = 0;
		int before = core->frameCounter(core), n = 0;
		core->setKeys(core, 0x3FF & ~number(line, "keyinput", 0x3FF));
		fprintf(f, "{\"ok\":true,\"writes\":[");
		do {
			pc = gba->cpu->gprs[ARM_PC];
			core->step(core);
			now = core->rawRead32(core, at, -1);
			if (now != old && n < 200) {
				fprintf(f, "%s[%u,%u,%u,%u]", n++ ? "," : "", pc, (uint32_t) gba->cpu->gprs[ARM_LR], gba->memory.io[GBA_REG(VCOUNT)], now);
			}
			old = now;
		} while ((int) core->frameCounter(core) == before);
		for (int i = 0; i < 200 && !answering(gba->cpu); ++i) {
			core->step(core);
		}
		for (int i = 0; i < 300000 && answering(gba->cpu); ++i) {
			core->step(core);
		}
		fprintf(f, "]}\n");
	} else if (!strcmp(cmd, "savestate_save") || !strcmp(cmd, "savestate_load")) {
		int ok = text(line, "path", path, sizeof(path)) && state(path, cmd[10] == 's');
		fprintf(f, ok ? "{\"ok\":true}\n" : "{\"ok\":false,\"error\":\"savestate\"}\n");
	} else if (!strcmp(cmd, "adopt")) {
		const char* wrong = text(line, "path", path, sizeof(path)) ? adopt(path) : "path";
		fprintf(f, wrong ? "{\"ok\":false,\"error\":\"%s\"}\n" : "{\"ok\":true}\n", wrong);
	} else if (!strcmp(cmd, "screenshot")) {
		fprintf(f, "{\"ok\":true,\"w\":%u,\"h\":%u,\"data\":\"", width, height);
		for (unsigned i = 0; i < width * height; ++i) {
			uint8_t rgb[3] = { video[i], video[i] >> 8, video[i] >> 16 };
			hex(f, rgb, 3);
		}
		fputs("\"}\n", f);
	} else if (!strcmp(cmd, "audio_samples")) {             /* what has sounded since the last time: left, right, left, ... */
		static int16_t samples[2 * 8192];
		size_t n = mAudioBufferRead(core->getAudioBuffer(core), samples, 8192);
		fprintf(f, "{\"ok\":true,\"rate\":%u,\"data\":\"", core->audioSampleRate(core));
		hex(f, (const uint8_t*) samples, n * 4);
		fputs("\"}\n", f);
	} else if (!strcmp(cmd, "audio_channel")) {             /* 0 to 3: squares, wave, noise; 4 and 5: the samples */
		core->enableAudioChannel(core, number(line, "id", 0), number(line, "on", 1));
		fputs("{\"ok\":true}\n", f);
	} else if (!strcmp(cmd, "state_hash")) {
		fprintf(f, "{\"ok\":true,\"cycles\":%llu", (unsigned long long) mTimingGlobalTime(&gba->timing));
		for (int i = 0; i < 5; ++i) {
			fprintf(f, ",\"%s\":\"%016llx\"", areas[i].name + 5, (unsigned long long) fnv(areas[i].at, areas[i].size));
		}
		fputs("}\n", f);
	} else if (!strcmp(cmd, "quit")) {
		fputs("{\"ok\":true}\n", f);
		fflush(f);
		if (!linked) {
			core->deinit(core);                     /* writes the save */
		}
		exit(0);
	} else {
		for (int i = 0; i < 5; ++i) {
			if (!strcmp(cmd, areas[i].name)) {
				long at = number(line, "offset", 0), n = number(line, "len", 0);
				if (at < 0 || n < 0 || at + n > (long) areas[i].size) {
					break;
				}
				fputs("{\"ok\":true,\"data\":\"", f);
				hex(f, areas[i].at + at, n);
				fputs("\"}\n", f);
				return;
			}
		}
		fputs("{\"ok\":false,\"error\":\"the original does not know this command, or not this address\"}\n", f);
	}
}

/* A console with this game in it, not yet switched on. */
static int insert(const char* rom, const char* save) {
	core = mCoreFind(rom);
	if (!core || !core->init(core)) {
		fprintf(stderr, "no game in %s\n", rom);
		return 0;
	}
	mCoreInitConfig(core, NULL);
	core->baseVideoSize(core, &width, &height);
	video = calloc(width * height, sizeof(*video));
	core->setVideoBuffer(core, video, width);
	core->setAudioBufferSize(core, 8192);
	if (!mCoreLoadFile(core, rom) || !mCoreLoadSaveFile(core, save, false)) {
		fprintf(stderr, "cannot load the game or its save\n");
		return 0;
	}
	return 1;
}

int main(int argc, char** argv) {
	if (argc != 4 && argc != 6) {
		return 2;
	}
	mLogSetDefaultLogger(&logger);
	linked = argc == 6;
	if (linked) {
		GBASIOLockstepCoordinatorInit(&cable);
	}
	for (int i = 0; i <= linked; ++i) {
		if (!insert(argv[2 + 2 * i], argv[3 + 2 * i])) {
			return 1;
		}
		struct Side* side = &sides[i];
		side->core = core;
		side->video = video;
		if (linked) {
			side->user = (struct mLockstepUser) { .sleep = fall_asleep, .wake = wake_up, .requestedId = wanted_place };
			GBASIOLockstepDriverCreate(&side->driver, &side->user);
			GBASIOLockstepCoordinatorAttach(&cable, &side->driver);
			core->setPeripheral(core, mPERIPH_GBA_LINK_PORT, &side->driver.d);
		}
	}
	for (int i = 0; i <= linked; ++i) {
		sides[i].core->reset(sides[i].core);
	}

	int one = 1, door = socket(AF_INET, SOCK_STREAM, 0);
	setsockopt(door, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
	struct sockaddr_in at = { .sin_family = AF_INET, .sin_port = htons(atoi(argv[1])), .sin_addr.s_addr = htonl(INADDR_LOOPBACK) };
	if (bind(door, (struct sockaddr*) &at, sizeof(at)) || listen(door, 1)) {
		perror("port");
		return 1;
	}
	printf("listening on 127.0.0.1:%s\n", argv[1]);
	fflush(stdout);
	int s = accept(door, 0, 0);
	setsockopt(s, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
	FILE *in = fdopen(s, "r"), *out = fdopen(dup(s), "w");
	char* line = 0;
	size_t room = 0;
	while (getline(&line, &room, in) > 0) {
		answer(out, line);
		fflush(out);
	}
	if (!linked) {
		core->deinit(core);
	}
	return 0;
}
