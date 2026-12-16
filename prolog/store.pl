%% Load the active rule rows for one jurisdiction, then answer one item.
%% Connection string: YANTRA_PG. Jurisdiction atom: YANTRA_JURISDICTION.
%% Optional item facts: YANTRA_ATTRS (a .pl file of attr/3 and attr_unknown/2).
%% Optional chapter hints: YANTRA_CANDIDATES, a Prolog list.
%% YANTRA_COND, YANTRA_DRIFT or YANTRA_NODES select a side query.

:- use_module(library(postgres)).
:- use_module(library(lists)).

clear_rules :-
    retractall(node(_, _, _, _)),
    retractall(guard(_, _)),
    retractall(exclusion(_, _, _, _)),
    retractall(class_member(_, _)),
    retractall(attr_domain(_, _)),
    retractall(attr_doc(_, _)).

load_active(Info, Jurisdiction) :-
    clear_rules,
    pg_connect(Info, C),
    load_rows(C, Jurisdiction),
    pg_disconnect(C),
    ( getenv('YANTRA_EXTRA', Extra) -> load_file(Extra) ; true ),
    audit_tree.

load_rows(C, Jurisdiction) :-
    (   pg_query(C,
            'SELECT prolog_code FROM rules WHERE jurisdiction = $1 AND status = $2 ORDER BY id',
            [Jurisdiction, active],
            row(Code)),
        load_code(Code),
        fail
    ;   true
    ).

load_code(Code) :-
    open_string(Code, S),
    load_stream(S),
    close(S).

load_stream(S) :-
    read_term(S, T, []),
    (   T == end_of_file
    ->  true
    ;   assert_rule(T),
        load_stream(S)
    ).

assert_rule((:- _)) :- !.
assert_rule(T) :- assertz(T).

audit_tree :-
    unique_nodes,
    unique_guards,
    parents_exist,
    guards_cover_nodes.

unique_nodes :-
    findall(Id, node(Id, _, _, _), Ids),
    must_unique(Ids, node).
unique_guards :-
    findall(Id, guard(Id, _), Ids),
    must_unique(Ids, guard).

must_unique(Ids, Kind) :-
    sort(Ids, Unique),
    length(Ids, N),
    length(Unique, M),
    (   N =:= M
    ->  true
    ;   throw(error(duplicate(Kind), audit_tree))
    ).

parents_exist :-
    node(_, Parent, _, _),
    Parent \== root,
    \+ node(Parent, _, _, _),
    throw(error(missing_parent(Parent), audit_tree)).
parents_exist.

guards_cover_nodes :-
    node(Id, _, _, _),
    \+ guard(Id, _),
    throw(error(missing_guard(Id), audit_tree)).
guards_cover_nodes :-
    guard(Id, _),
    \+ node(Id, _, _, _),
    throw(error(missing_node(Id), audit_tree)).
guards_cover_nodes.

run :-
    catch(run_body, E, (write('status error'), nl, writeq(E), nl, halt(2))),
    !,
    halt(0).
run :-
    write('status error'), nl,
    write('run failed'), nl,
    halt(1).

run_body :-
    getenv('YANTRA_PG', Info),
    ( getenv('YANTRA_JURISDICTION', J) -> true ; J = ca ),
    load_active(Info, J),
    ( getenv('YANTRA_ATTRS', F) -> load_file(F) ; true ),
    side_query.

load_file(F) :-
    open(F, read, S),
    load_stream(S),
    close(S).

side_query :-
    getenv('YANTRA_COND', A), !,
    read_term_from_atom(A, Cond, []),
    eval_cond(item, Cond, R),
    write('status eval'), nl,
    write('value '), writeq(R), nl.
side_query :-
    getenv('YANTRA_DRIFT', _), !,
    drift(Missing),
    write('status drift'), nl,
    write('missing'),
    forall(member(K, Missing), (write(' '), writeq(K))),
    nl.
side_query :-
    getenv('YANTRA_NODES', _), !,
    write('status nodes'), nl,
    forall(node(Id, _, _, _), (write('id '), writeq(Id), nl)).
side_query :-
    invalid_attrs(item, Bad),
    (   Bad \== []
    ->  emit(invalid(Bad))
    ;   decide(Result),
        emit(Result)
    ).

decide(Result) :-
    (   getenv('YANTRA_CANDIDATES', A)
    ->  read_term_from_atom(A, Cs, []),
        classify_candidates(item, Cs, Result)
    ;   classify(item, Result)
    ).

:- initialization(run).
