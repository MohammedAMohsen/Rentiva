import { startSession } from './account/session'

if (import.meta.env.MODE !== 'prototype') startSession()

void import('./main')
