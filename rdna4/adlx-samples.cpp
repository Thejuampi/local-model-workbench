// Optional companion for the engine incident capture. Uses the driver's ADLX runtime.
#include "SDK/ADLXHelper/Windows/Cpp/ADLXHelper.h"
#include "SDK/Include/IPerformanceMonitoring3.h"
#include <windows.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>

using namespace adlx;

int wmain(int argc, wchar_t **argv) {
    if (argc != 3) return 1;
    HANDLE engine = OpenProcess(SYNCHRONIZE, FALSE, wcstoul(argv[1], nullptr, 10));
    if (!engine) return 2;
    FILE *file = _wfopen(argv[2], L"wb");
    if (!file) return 3;
    ADLXHelper helper;
    if (!ADLX_SUCCEEDED(helper.Initialize())) { fputs("ADLX initialization failed\n", file); fclose(file); return 4; }
    IADLXGPUListPtr gpus;
    IADLXPerformanceMonitoringServicesPtr service;
    if (!ADLX_SUCCEEDED(helper.GetSystemServices()->GetGPUs(&gpus)) || !gpus || gpus->Empty() ||
        !ADLX_SUCCEEDED(helper.GetSystemServices()->GetPerformanceMonitoringServices(&service)) || !service) {
        fputs("ADLX monitoring unavailable\n", file); fclose(file); return 5;
    }
    fputs("seq,utc,adapter_index,gpu_MHz,vram_MHz,vram_MiB,hotspot_C,board_W,gpu_percent (-1 = unavailable)\n", file);
    const long offset = ftell(file);
    unsigned long seq = 0;
    do {
        for (adlx_uint i = gpus->Begin(); i < gpus->End(); ++i) {
            IADLXGPUPtr gpu;
            IADLXGPUMetricsPtr m;
            if (!ADLX_SUCCEEDED(gpus->At(i, &gpu)) || !gpu) continue;
            adlx_int clock = -1, vramClock = -1, vram = -1;
            adlx_double hotspot = -1, power = -1, usage = -1;
            if (ADLX_SUCCEEDED(service->GetCurrentGPUMetrics(gpu, &m)) && m) {
                if (!ADLX_SUCCEEDED(m->GPUClockSpeed(&clock))) clock = -1;
                if (!ADLX_SUCCEEDED(m->GPUVRAMClockSpeed(&vramClock))) vramClock = -1;
                if (!ADLX_SUCCEEDED(m->GPUVRAM(&vram))) vram = -1;
                if (!ADLX_SUCCEEDED(m->GPUHotspotTemperature(&hotspot))) hotspot = -1;
                if (!ADLX_SUCCEEDED(m->GPUTotalBoardPower(&power))) power = -1;
                if (!ADLX_SUCCEEDED(m->GPUUsage(&usage))) usage = -1;
            }
            SYSTEMTIME utc;
            GetSystemTime(&utc);
            char row[160];
            int n = snprintf(row, sizeof row, "%lu,%04u-%02u-%02uT%02u:%02u:%02u.%03uZ,%u,%d,%d,%d,%.1f,%.1f,%.1f",
                seq, utc.wYear, utc.wMonth, utc.wDay, utc.wHour, utc.wMinute, utc.wSecond, utc.wMilliseconds,
                i, clock, vramClock, vram, hotspot, power, usage);
            if (n < 0 || size_t(n) >= sizeof row) return 6;
            memset(row + n, ' ', sizeof row - n);
            row[sizeof row - 1] = '\n';
            if (fseek(file, offset + long(seq++ % 120) * sizeof row, SEEK_SET) ||
                fwrite(row, 1, sizeof row, file) != sizeof row || fflush(file)) return 7;
        }
    } while (WaitForSingleObject(engine, 1000) == WAIT_TIMEOUT);
    CloseHandle(engine);
    fclose(file);
    return 0;
}
