import client from './client'

export const getQueueStatus = () => client.get('/queue/status')

export const getWorkers = () => client.get('/queue/workers')
