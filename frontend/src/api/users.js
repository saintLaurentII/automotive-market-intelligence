import client from './client'

export const getMe = () => client.get('/users/me')

export const updateMe = (data) => client.patch('/users/me', data)

export const deleteMe = (current_password) =>
  client.delete('/users/me', { data: { current_password } })
