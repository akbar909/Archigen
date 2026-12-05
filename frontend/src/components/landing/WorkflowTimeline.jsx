import { Box, DraftingCompass, PencilLine } from 'lucide-react'

const WORKFLOW = [
  {
    title: 'Describe your home',
    description: 'Write a brief or use the Design Wizard to specify your plot, storeys, rooms and preferences.',
    icon: PencilLine,
  },
  {
    title: 'Review and edit the plan',
    description: 'Inspect each floor, adjust the layout and check flagged issues before building the model.',
    icon: DraftingCompass,
  },
  {
    title: 'Explore your design in 3D',
    description: 'Build the furnished model, inspect it from outside or switch to first-person walkthrough.',
    icon: Box,
  },
]

export default function WorkflowTimeline() {
  return (
    <section className="landing-workflow" id="workflow" aria-labelledby="landing-workflow-title">
      <div className="landing-container">
        <h2 id="landing-workflow-title">How ArchiGen works</h2>
        <ol className="landing-workflow-steps">
          {WORKFLOW.map(({ title, description, icon: Icon }) => (
            <li key={title}>
              <Icon size={23} aria-hidden="true" />
              <h3>{title}</h3>
              <p>{description}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}
