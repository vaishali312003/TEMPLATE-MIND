import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

export function useAction() {
  const [error, setError] = useState('')
  const mutation = useMutation({
    mutationFn: async (action: () => Promise<unknown>) => action(),
    onError: (error) => setError(error instanceof Error ? error.message : 'Something went wrong.'),
    onSuccess: () => setError(''),
  })

  async function run(action: () => Promise<unknown>) {
    await mutation.mutateAsync(action)
  }

  return { busy: mutation.isPending, error, run }
}

export function useLoad<T extends object>(load: () => Promise<T>, key: string) {
  const queryClient = useQueryClient()
  const [localData, setLocalData] = useState<T>()
  const query = useQuery({
    queryKey: ['load', key],
    queryFn: load,
    refetchInterval: (query) => {
      const data = query.state.data as T | undefined
      if (!data) return 2000
      const status = 'status' in data ? String(data.status) : ''
      return status === 'pending' || status === 'processing' || status === 'generating' ? 2000 : false
    },
  })

  const data = localData ?? query.data
  function setData(next: T | undefined) {
    setLocalData(next)
    if (next) {
      queryClient.setQueryData(['load', key], next)
    }
  }

  return {
    data,
    setData,
    error: query.error instanceof Error ? query.error.message : '',
  }
}
