/* eslint-disable react/prop-types */
import { LoaderCircle } from 'lucide-react'
import './admin-loading.css'

export default function AdminLoader({ label }) {
  return (
    <div className="admin-loader" role="status">
      <LoaderCircle size={24} aria-hidden="true" />
      <span>{label}</span>
    </div>
  )
}
