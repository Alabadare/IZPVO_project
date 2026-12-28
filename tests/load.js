import http from 'k6/http';
import { check } from 'k6';

export const options = {
  stages: [
    { duration: '30s', target: 20 },
    { duration: '1m', target: 100 },
    { duration: '1m', target: 200 },
    { duration: '30s', target: 0 },
  ],
};

export default function () {
  const r = http.get('http://nginx/documents?category=diabetes&year=2024');
  check(r, { 'status is 200': (x) => x.status === 200 });
}
