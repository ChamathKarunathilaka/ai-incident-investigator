import { useEffect, useState } from 'react';
import { checkAiService, checkBackend, checkPrometheus } from '../api/systemStatus';
import type { ServiceHealth } from '../api/systemStatus';

export interface SystemStatus {
  backend: ServiceHealth;
  aiService: ServiceHealth;
  prometheus: ServiceHealth;
  /** No direct browser-reachable Kafka health check exists (it isn't an
   * HTTP service) - this mirrors backend reachability as the best available
   * proxy and is labeled as such in the UI (SystemStatusBar), rather than
   * claiming a real independent check. */
  kafkaProxiedViaBackend: ServiceHealth;
}

const REFRESH_INTERVAL_MS = 15_000;

export function useSystemStatus(): SystemStatus {
  const [status, setStatus] = useState<SystemStatus>({
    backend: 'checking',
    aiService: 'checking',
    prometheus: 'checking',
    kafkaProxiedViaBackend: 'checking',
  });

  useEffect(() => {
    let cancelled = false;

    const check = () => {
      checkBackend().then((backend) => {
        if (cancelled) return;
        setStatus((prev) => ({ ...prev, backend, kafkaProxiedViaBackend: backend }));
      });
      checkAiService().then((aiService) => {
        if (cancelled) return;
        setStatus((prev) => ({ ...prev, aiService }));
      });
      checkPrometheus().then((prometheus) => {
        if (cancelled) return;
        setStatus((prev) => ({ ...prev, prometheus }));
      });
    };

    check();
    const interval = setInterval(check, REFRESH_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, []);

  return status;
}
