# SIE server evictions since 2026-12-02T12:30:00Z (from docker logs)

Container env: SIE_IDLE_EVICT_S=120, SIE_MEMORY_PRESSURE_THRESHOLD_PERCENT=50

- memory-monitor evictions: 110 (pressure min 50.0, median 54.3, max 66.1)
- pre-load evictions: 212 (pressure median 53.1)
- idle evictions: 20
- whisper unloaded by the server: 80
- in-flight requests killed by an eviction ('drain failed'): 81
- server shutdowns (restarts): 67
