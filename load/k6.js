import http from 'k6/http';
import { check, sleep } from 'k6';

// Spike on the CPU-bound route, hold, then drop to zero so scale-down is visible.
export const options = {
  stages: [
    { duration: '30s', target: 40 },
    { duration: '2m', target: 40 },
    { duration: '10s', target: 0 },
  ],
};

const BASE = __ENV.BASE_URL || 'http://localhost:8088';

export default function () {
  const res = http.get(`${BASE}/api/compute?n=2000000`);
  check(res, { 'status 200': (r) => r.status === 200 });
  // Light mix of cached traffic.
  http.get(`${BASE}/api/data/${Math.floor(Math.random() * 20)}`);
  sleep(0.1);
}
