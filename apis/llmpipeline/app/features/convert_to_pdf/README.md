### Requirements

Install below dependencies in your system to enable document conversions:

```sh
sudo apt update
sudo apt install texlive texlive-latex-extra
```

The Docker image (`Dockerfile`) installs pandoc but not LaTeX, so PDF conversion does not work in it as built.
