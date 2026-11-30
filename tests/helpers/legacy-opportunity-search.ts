import type { Opportunity } from "../../lib/opportunities.ts"

export type Filters = {
  type: string
  location: string
  mode: string
  category: string
  sort: string
  timePeriod: string
  compensation: string
}

export function filterOpportunities(items: Opportunity[], query: string, filters: Filters) {
  const normalized = query.trim().toLowerCase()
  const filtered = items.filter((item) => {
    const text = [item.title, item.organization, item.type, item.category, item.location, item.description, ...item.skills].join(" ").toLowerCase()
    const matchesQuery = !normalized || normalized.split(/\s+/).every((word) => text.includes(word))
    const postedDaysAgo = item.posted === "Today"
      ? 0
      : item.posted === "This week"
        ? 7
        : Number(item.posted.match(/^(\d+)\s+days?\s+ago$/)?.[1] ?? Infinity)
    const amountMatch = item.compensation.match(/\$\s*([\d,]+(?:\.\d+)?)\s*(k)?/i)
    const amount = amountMatch
      ? Number(amountMatch[1].replace(/,/g, "")) * (amountMatch[2] ? 1000 : 1)
      : 0
    const compensation = item.compensation.toLowerCase()
    const matchesTimePeriod = filters.timePeriod === "Any time"
      || (filters.timePeriod === "Today" && postedDaysAgo === 0)
      || (filters.timePeriod === "Past 7 days" && postedDaysAgo <= 7)
      || (filters.timePeriod === "Past 30 days" && postedDaysAgo <= 30)
    const matchesCompensation = filters.compensation === "Any"
      || (filters.compensation === "hourly-40" && compensation.includes("/ hour") && amount >= 40)
      || (filters.compensation === "annual-80" && compensation.includes("/ year") && amount >= 80000)
      || (filters.compensation === "funding" && (
        item.type === "Scholarship" || /tuition|stipend|\/ month/.test(compensation)
      ))
    return matchesQuery && (filters.type === "All" || item.type === filters.type)
      && (!filters.location || item.location.toLowerCase().includes(filters.location.toLowerCase()))
      && (filters.mode === "Any" || item.mode === filters.mode)
      && (filters.category === "All fields" || item.category === filters.category)
      && matchesTimePeriod
      && matchesCompensation
  })
  if (filters.sort === "Deadline") return filtered.sort((a, b) => a.deadline.localeCompare(b.deadline))
  if (filters.sort === "Newest") return filtered.sort((a, b) => a.posted.localeCompare(b.posted))
  return filtered
}
