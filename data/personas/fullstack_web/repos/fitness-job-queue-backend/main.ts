import * as redis from 'redis';
import * as docker from 'docker';
import * as prisma from 'prisma';

export async function handler(req: Request) {
  return new Response('ok');
}
