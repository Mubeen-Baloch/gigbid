import * as redis from 'redis';
import * as express from 'express';
import * as bullmq from 'bullmq';

export async function handler(req: Request) {
  return new Response('ok');
}
