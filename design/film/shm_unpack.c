// Zero-copy /dev/shm frame reader, exact-pixel deduplicator, RGB-packed dual-theme unpacker,
// and direct BT.709 full-range RGB -> YUV444p converter writing straight to ffmpeg FIFOs.
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

static inline uint8_t clamp_u8(int v) {
    return (uint8_t)(v < 0 ? 0 : (v > 255 ? 255 : v));
}

static inline void rgb_to_yuv(int r, int g, int b, uint8_t *y, uint8_t *u, uint8_t *v) {
    int yv = (13933 * r + 46871 * g + 4732 * b + 32768) >> 16;
    int uv = ((-7509 * r - 25259 * g + 32768 * b + 32768) >> 16) + 128;
    int vv = ((32768 * r - 29763 * g - 3005 * b + 32768) >> 16) + 128;
    *y = clamp_u8(yv);
    *u = clamp_u8(uv);
    *v = clamp_u8(vv);
}

static int write_all(int fd, const uint8_t *buf, size_t n) {
    size_t off = 0;
    while (off < n) {
        ssize_t w = write(fd, buf + off, n - off);
        if (w <= 0) return -1;
        off += (size_t)w;
    }
    return 0;
}

static void save_still_rgb(const char *path, const uint8_t *rgb, size_t n) {
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd >= 0) {
        write_all(fd, rgb, n);
        close(fd);
    }
}

// Ground, ink, soft and red, of the light film and then of the dark one, as they stand in src/Film.tsx.
static int color[8][3];

static uint8_t blend(int theme, int k, int ground, int ink, int soft, int red) {
    const int (*c)[3] = (const int (*)[3])&color[theme * 4];
    return (uint8_t)((ground * c[0][k] + ink * c[1][k] + soft * c[2][k] + red * c[3][k] + 127) / 255);
}

int main(void) {
    uint8_t *shm_map = NULL;
    size_t shm_size = 0, slot_cap = 0, npix = 0;
    int W = 0, H = 0;
    int fd1 = -1, fd2 = -1;
    uint8_t *prev_raw = NULL, *yuv1 = NULL, *yuv2 = NULL, *rgb1 = NULL, *rgb2 = NULL;
    int has_prev = 0;

    char line[1024];
    while (fgets(line, sizeof(line), stdin)) {
        if (strncmp(line, "OPEN_SHM ", 9) == 0) {
            char shm_path[512];
            unsigned long long sc = 0;
            char hex[8][8];
            if (sscanf(line + 9, "%511s %llu %d %d %7s %7s %7s %7s %7s %7s %7s %7s", shm_path, &sc, &W, &H, hex[0], hex[1], hex[2], hex[3], hex[4], hex[5], hex[6], hex[7]) != 12) return 1;
            for (int i = 0; i < 8; i++)
                if (sscanf(hex[i], "#%2x%2x%2x", (unsigned *)&color[i][0], (unsigned *)&color[i][1], (unsigned *)&color[i][2]) != 3) return 1;
            if (shm_map) munmap(shm_map, shm_size);
            int fd = open(shm_path, O_RDONLY);
            if (fd < 0) { perror("open shm"); return 1; }
            struct stat st;
            fstat(fd, &st);
            shm_size = (size_t)st.st_size;
            shm_map = mmap(NULL, shm_size, PROT_READ, MAP_SHARED, fd, 0);
            close(fd);
            if (shm_map == MAP_FAILED) { perror("mmap"); return 1; }
            slot_cap = (size_t)sc;
            npix = (size_t)W * (size_t)H;
            free(prev_raw); free(yuv1); free(yuv2); free(rgb1); free(rgb2);
            prev_raw = malloc(npix * 4);
            yuv1 = malloc(npix * 3);
            yuv2 = malloc(npix * 3);
            rgb1 = malloc(npix * 3);
            rgb2 = malloc(npix * 3);
            has_prev = 0;
            fputs("OK\n", stdout);
            fflush(stdout);
        } else if (strncmp(line, "OPEN_OUT ", 9) == 0) {
            char p1[512], p2[512];
            if (sscanf(line + 9, "%511s %511s", p1, p2) != 2) return 1;
            if (fd1 >= 0) { close(fd1); fd1 = -1; }
            if (fd2 >= 0) { close(fd2); fd2 = -1; }
            if (p1[0] != '-') { fd1 = open(p1, O_WRONLY); if (fd1 < 0) { perror("open p1"); return 2; } }
            if (p2[0] != '-') { fd2 = open(p2, O_WRONLY); if (fd2 < 0) { perror("open p2"); return 2; } }
            has_prev = 0;
            fputs("OK\n", stdout);
            fflush(stdout);
        } else if (strncmp(line, "CLOSE_OUT", 9) == 0) {
            if (fd1 >= 0) { close(fd1); fd1 = -1; }
            if (fd2 >= 0) { close(fd2); fd2 = -1; }
            has_prev = 0;
            fputs("OK\n", stdout);
            fflush(stdout);
        } else if (strncmp(line, "FRAME ", 6) == 0) {
            int slot = 0, mode = 0;
            char still1[512], still2[512];
            if (sscanf(line + 6, "%d %d %511s %511s", &slot, &mode, still1, still2) != 4) return 1;
            const uint8_t *src = shm_map + (size_t)slot * slot_cap;
            int need_s1 = (still1[0] != '-');
            int need_s2 = (still2[0] != '-');
            if (has_prev && !need_s1 && !need_s2 && memcmp(src, prev_raw, npix * 4) == 0) {
                fputs("DUP\n", stdout);
                fflush(stdout);
                continue;
            }
            int is_dup = (has_prev && memcmp(src, prev_raw, npix * 4) == 0);
            if (!is_dup) {
                memcpy(prev_raw, src, npix * 4);
                has_prev = 1;
            }
            if (mode == 0) {
                uint8_t *Y = yuv1, *U = yuv1 + npix, *V = yuv1 + 2 * npix;
                for (size_t i = 0; i < npix; i++) {
                    int b = src[i * 4 + 0], g = src[i * 4 + 1], r = src[i * 4 + 2];
                    if (!is_dup) rgb_to_yuv(r, g, b, &Y[i], &U[i], &V[i]);
                    if (need_s1) { rgb1[i*3]=(uint8_t)r; rgb1[i*3+1]=(uint8_t)g; rgb1[i*3+2]=(uint8_t)b; }
                }
                if (!is_dup && fd1 >= 0 && write_all(fd1, yuv1, npix * 3) != 0) return 3;
                if (need_s1) save_still_rgb(still1, rgb1, npix * 3);
            } else {
                uint8_t *Y1 = yuv1, *U1 = yuv1 + npix, *V1 = yuv1 + 2 * npix;
                uint8_t *Y2 = yuv2, *U2 = yuv2 + npix, *V2 = yuv2 + 2 * npix;
                for (size_t i = 0; i < npix; i++) {
                    int wr = src[i * 4 + 0], ws = src[i * 4 + 1], wi = src[i * 4 + 2];
                    int wg = 255 - wi - ws - wr;
                    if (wg < 0) wg = 0;
                    int lr = blend(0, 0, wg, wi, ws, wr);
                    int lg = blend(0, 1, wg, wi, ws, wr);
                    int lb = blend(0, 2, wg, wi, ws, wr);
                    int dr = blend(1, 0, wg, wi, ws, wr);
                    int dg = blend(1, 1, wg, wi, ws, wr);
                    int db = blend(1, 2, wg, wi, ws, wr);
                    if (!is_dup) {
                        rgb_to_yuv(lr, lg, lb, &Y1[i], &U1[i], &V1[i]);
                        rgb_to_yuv(dr, dg, db, &Y2[i], &U2[i], &V2[i]);
                    }
                    if (need_s1) { rgb1[i*3]=(uint8_t)lr; rgb1[i*3+1]=(uint8_t)lg; rgb1[i*3+2]=(uint8_t)lb; }
                    if (need_s2) { rgb2[i*3]=(uint8_t)dr; rgb2[i*3+1]=(uint8_t)dg; rgb2[i*3+2]=(uint8_t)db; }
                }
                if (!is_dup && fd1 >= 0 && write_all(fd1, yuv1, npix * 3) != 0) return 3;
                if (!is_dup && fd2 >= 0 && write_all(fd2, yuv2, npix * 3) != 0) return 3;
                if (need_s1) save_still_rgb(still1, rgb1, npix * 3);
                if (need_s2) save_still_rgb(still2, rgb2, npix * 3);
            }
            fputs(is_dup ? "DUP\n" : "EMIT\n", stdout);
            fflush(stdout);
        } else if (strncmp(line, "QUIT", 4) == 0) {
            break;
        }
    }
    if (fd1 >= 0) close(fd1);
    if (fd2 >= 0) close(fd2);
    if (shm_map) munmap(shm_map, shm_size);
    free(prev_raw); free(yuv1); free(yuv2); free(rgb1); free(rgb2);
    return 0;
}
