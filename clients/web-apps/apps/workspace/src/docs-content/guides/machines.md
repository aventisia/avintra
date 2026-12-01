The **Machines** page lets you monitor the machines (runners) that execute your agents. A machine is a computer running the Avintra runner that picks up and executes jobs.

## Purpose

Machines are the compute that runs your automations. This page lets you see the machines registered with the platform, monitor their health, and assign agents to them so your jobs have somewhere to run.

## How machines are registered

Machines are **not created manually on this page**. A machine registers itself automatically when you install and run the Avintra runner app on a computer. Once the runner connects, the machine appears here.

## The table

Above the table, a summary shows how many machines you have and how many are in each status. The table shows columns such as:

- **Name** — the machine's name.
- **Status** — **Idle**, **Online**, **Offline**, **Running**, or **Stopped**.
- **Agents** — the number of agents assigned to this machine.
- **Last checked in** — when the machine last reported in.
- **OS type**, **Username**, **Hostname**, **Disabled**, and **Registered at** — details of the machine.

## Row actions (the three dots)

Each row has a **⋮** menu with these actions:

- **View** — open the machine details.
- **Edit** — choose the agents that can run on the machine (**Machine agents**), or turn on **Disable machine** to stop it from receiving jobs. The machine's ID, host name, and name are read-only.
- **Delete** — remove the machine from the platform.

## Tips

- Keep machines healthy and online to avoid execution failures.
- Monitor the **Status** column to spot offline machines.
- Install and run the Avintra runner on a computer to add a new machine.
