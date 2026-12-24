export const card = 'sheet'

export const ErrorText = ({ text }: { text: string }) =>
  text ? <p role="alert" className="text-red-700">{text}</p> : null

const MAX = 25 * 1024 * 1024

export function checkFileSizes(data: FormData) {
  for (const v of data.values())
    if (v instanceof File && v.size > MAX) throw new Error(`${v.name} is over 25 MB.`)
}

