import client from './client'

export const getBrands = () => client.get('/catalog/brands')

export const getModels = (brand) => client.get(`/catalog/brands/${brand}/models`)
