import client from './client'

export const getSearches = () => client.get('/searches/')

export const getSearch = (id) => client.get(`/searches/${id}`)

export const createSearch = (data) => {
  const { brand, model, ...criteria } = data
  return client.post('/searches/', criteria, { params: { brand, model } })
}

export const updateSearch = (id, data) => client.patch(`/searches/${id}`, data)

export const deactivateSearch = (id) =>
  client.patch(`/searches/${id}/deactivate`)

export const reactivateSearch = (id) =>
  client.patch(`/searches/${id}/reactivate`)

export const deleteSearch = (id) => client.delete(`/searches/${id}/delete`)

export const getSearchResults = (id) => client.get(`/searches/${id}/results`)
