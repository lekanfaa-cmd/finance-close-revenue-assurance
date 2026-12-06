.PHONY: all data run test clean
all: data run test
data:
	python src/generate_data.py --out data
run:
	python src/run_reconciliation.py --data data --out outputs
test:
	python -m unittest discover -s tests -v
clean:
	rm -rf outputs/*.csv outputs/charts/*.png
